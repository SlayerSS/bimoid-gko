"""Передача файлов так, как это делает Bimoid: напрямую, обратным соединением и через прокси."""

from __future__ import annotations

import calendar
import os
import queue
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

from bimoid_gko import protocol as P

ACCEPT = 1
DECLINE = 2
DISABLED = 3
NOT_ALLOWED = 4
CANCEL = 1
TRY_REVERSE = 3
TRY_PROXY = 4
READY = 6
CHUNK = 0x800

REPLY_TEXT = {
    DECLINE: "Собеседник отклонил файл",
    DISABLED: "У собеседника отключён приём файлов",
    NOT_ALLOWED: "Собеседник не разрешил передачу файла",
}


def human_size(n: int) -> str:
    value = float(max(0, int(n)))
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            if unit == "Б":
                return f"{int(value)} {unit}"
            text = f"{value:.1f}".replace(".", ",")
            if text.endswith(",0"):
                text = text[:-2]
            return f"{text} {unit}"
        value /= 1024
    return f"{int(n)} Б"


def months_ago(months: int) -> float:
    now = datetime.now()
    month = now.month - int(months)
    year = now.year
    while month <= 0:
        month += 12
        year -= 1
    day = min(now.day, calendar.monthrange(year, month)[1])
    return datetime(year, month, day, now.hour, now.minute, now.second).timestamp()


def folder_files(root: Path):
    if not root.is_dir():
        return
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        yield path


def folder_size(root: Path) -> int:
    total = 0
    for path in folder_files(root):
        try:
            total += path.stat().st_size
        except OSError:
            continue
    return total


def purge_older(root: Path, months: int, keep: set[str] | None = None) -> int:
    """Удаляет файлы старше указанного числа месяцев. Корень папки не трогает."""
    if months <= 0 or not root.is_dir():
        return 0
    busy = keep or set()
    cutoff = months_ago(months)
    removed = 0
    for path in list(folder_files(root)):
        if str(path) in busy:
            continue
        try:
            if path.stat().st_mtime >= cutoff:
                continue
            path.unlink()
            removed += 1
        except OSError:
            continue
    dirs = [path for path in root.rglob("*") if path.is_dir() and not path.is_symlink()]
    for path in sorted(dirs, key=lambda item: len(item.parts), reverse=True):
        try:
            path.rmdir()
        except OSError:
            continue
    return removed


def safe_name(name: str) -> str:
    base = (name or "").replace("\\", "/").split("/")[-1].strip().strip(".")
    cleaned = "".join(ch if ch not in '<>:"|?*\0' else "_" for ch in base)
    return cleaned or "файл"


def place(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / safe_name(name)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    number = 2
    while True:
        candidate = directory / f"{stem} ({number}){suffix}"
        if not candidate.exists():
            return candidate
        number += 1


def listen_socket() -> tuple[socket.socket, int]:
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", 0))
    sock.listen(1)
    return sock, sock.getsockname()[1]


def tune(sock: socket.socket) -> None:
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass
    sock.settimeout(0.5)


class Link:
    def __init__(self, sock: socket.socket, stop: threading.Event):
        self.sock = sock
        self.stop = stop
        self.buf = bytearray()
        self.seq = 0
        self.lock = threading.Lock()
        tune(sock)

    def send(self, factory) -> None:
        with self.lock:
            packet = factory(self.seq)
            self.seq += 1
        self.sock.sendall(packet)

    def next_packet(self, idle: float = 90):
        deadline = time.time() + idle
        while not self.stop.is_set():
            while True:
                packet = P.pop_packet(self.buf)
                if packet is None:
                    break
                return packet
            if time.time() > deadline:
                raise TimeoutError("Нет данных по файлу")
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                raise ConnectionError("Соединение закрыто")
            deadline = time.time() + idle
            self.buf.extend(chunk)
        raise RuntimeError("Передача отменена")


def _flag(data: bytes) -> bool:
    return bool(data) and data[0] == 1


class Receiver(threading.Thread):
    def __init__(self, events, my_account: str, local_ip: str, offer: dict, directory: Path, answer, control):
        super().__init__(name="bimoid-recv", daemon=True)
        self.events = events
        self.my_account = my_account
        self.local_ip = local_ip or "127.0.0.1"
        self.offer = offer
        self.directory = Path(directory)
        self.answer = answer
        self.control = control
        self.unique = offer["unique"]
        self.id = self.unique.hex()
        self.inbox: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.listener: socket.socket | None = None
        self.data: socket.socket | None = None
        self.partial: Path | None = None
        self.saved: list[str] = []
        self.total_got = 0

    def push(self, item) -> None:
        self.inbox.put(item)
        if item[0] == "ctrl" and item[1] == CANCEL:
            self.stop.set()
            self._close_data()

    def cancel(self) -> None:
        self.stop.set()
        try:
            self.control(self.unique, CANCEL)
        except Exception:
            pass
        self._close_data()

    def run(self) -> None:
        self.events.put(("file_state", self.id, "wait", "Подключение…"))
        try:
            self._transfer()
            self.events.put(("file_done", self.id, self.saved))
        except Exception as exc:
            self._drop_partial()
            text = "Передача отменена" if self.stop.is_set() else (str(exc) or "Не удалось получить файл")
            self.events.put(("file_fail", self.id, text))
        finally:
            self._close()

    def _transfer(self) -> None:
        self.listener, port = listen_socket()
        self.answer(self.unique, ACCEPT, self.local_ip, port)
        code = self._wait_ctrl(30)
        if code == CANCEL:
            raise RuntimeError("Собеседник отменил передачу")
        if code == TRY_PROXY and self._via_proxy():
            return
        if self.offer.get("host") and self.offer.get("port"):
            try:
                sock = socket.create_connection((self.offer["host"], int(self.offer["port"])), 8)
            except OSError:
                sock = None
            if sock is not None:
                self.data = sock
                self._pull(sock, first_hello=True, answer_hello=False)
                return
        self.control(self.unique, TRY_REVERSE)
        sock = self._accept(20)
        if sock == "proxy":
            if self._via_proxy(wait=False):
                return
            raise RuntimeError("Прокси передачи файлов недоступен")
        if sock is not None:
            self.data = sock
            self._pull(sock, first_hello=False, answer_hello=True)
            return
        if self._via_proxy(wait=True):
            return
        raise RuntimeError("Не удалось подключиться для приёма файла")

    def _via_proxy(self, wait: bool = False) -> bool:
        host, port = self.offer.get("proxy_host") or "", int(self.offer.get("proxy_port") or 0)
        if not host or not port:
            return False
        if wait:
            code = self._wait_ctrl(12)
            if code == CANCEL:
                raise RuntimeError("Собеседник отменил передачу")
        try:
            sock = socket.create_connection((host, port), 10)
        except OSError:
            return False
        self.data = sock
        self._pull(sock, first_hello=True, answer_hello=False)
        return True

    def _pull(self, sock: socket.socket, first_hello: bool, answer_hello: bool) -> None:
        link = Link(sock, self.stop)
        if first_hello:
            link.send(lambda seq: P.pkt_ft_hello(seq, self.my_account, self.unique))
        current = None
        got = 0
        size = 0
        path = None
        paths: list[Path] = []
        total = int(self.offer.get("size") or 0)
        count = max(1, int(self.offer.get("count") or 1))
        try:
            while not self.stop.is_set():
                _typ, sub, _ident, payload = link.next_packet()
                fields = P.parse_wtlds(payload)
                if sub == 0x101:
                    raise RuntimeError("Собеседник сообщил об ошибке передачи")
                if sub == 0x102:
                    if answer_hello:
                        link.send(lambda seq: P.pkt_ft_hello(seq, self.my_account, self.unique))
                        answer_hello = False
                    continue
                if sub == 0x103:
                    if current is not None:
                        current.close()
                        self._drop_partial()
                    size = P.take_u64(fields.get(3, b"")) or 0
                    path = place(self.directory, P.utf(fields.get(4, b"")) or self.offer.get("name") or "файл")
                    self.partial = path
                    current = path.open("wb")
                    got = 0
                    link.send(lambda seq: P.pkt_ft_reply(seq, self.my_account, self.unique, 0))
                    continue
                if sub == 0x105 and current is not None:
                    blob = fields.get(5, b"")
                    if blob:
                        current.write(blob)
                        got += len(blob)
                    self._progress(self.total_got + got, total)
                    if got >= size:
                        current.close()
                        current = None
                        self.partial = None
                        paths.append(path)
                        self.total_got += got
                        last = _flag(fields.get(3, b"")) or len(paths) >= count
                        if last:
                            break
        finally:
            if current is not None:
                current.close()
        if self.stop.is_set():
            raise RuntimeError("Передача отменена")
        if not paths:
            raise RuntimeError("Файл не получен")
        self.saved = [str(item) for item in paths]

    def _progress(self, got: int, total: int) -> None:
        now = time.time()
        if got < total and now - getattr(self, "_tick", 0) < 0.25:
            return
        self._tick = now
        self.events.put(("file_progress", self.id, got, total))

    def _wait_ctrl(self, timeout: float):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.stop.is_set():
                raise RuntimeError("Передача отменена")
            try:
                item = self.inbox.get(timeout=0.3)
            except queue.Empty:
                continue
            if item[0] == "ctrl":
                return item[1]
        return None

    def _accept(self, timeout: float):
        if self.listener is None:
            return None
        self.listener.settimeout(0.4)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.stop.is_set():
                raise RuntimeError("Передача отменена")
            try:
                conn, _addr = self.listener.accept()
                return conn
            except socket.timeout:
                pass
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                continue
            if item[0] == "ctrl" and item[1] == CANCEL:
                raise RuntimeError("Собеседник отменил передачу")
            if item[0] == "ctrl" and item[1] == TRY_PROXY:
                return "proxy"
        return None

    def _drop_partial(self) -> None:
        path = self.partial
        self.partial = None
        if path is not None and path.exists() and str(path) not in self.saved:
            try:
                path.unlink()
            except OSError:
                pass

    def _close_data(self) -> None:
        sock = self.data
        self.data = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _close(self) -> None:
        self._close_data()
        sock = self.listener
        self.listener = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


class Sender(threading.Thread):
    def __init__(self, events, my_account: str, local_ip: str, account: str, paths: list[Path], proxy: tuple[str, int], ask, control):
        super().__init__(name="bimoid-send", daemon=True)
        self.events = events
        self.my_account = my_account
        self.local_ip = local_ip or "127.0.0.1"
        self.account = account
        self.paths = [Path(path) for path in paths]
        self.proxy_host, self.proxy_port = proxy
        self.ask = ask
        self.control = control
        self.unique = os.urandom(8)
        self.id = self.unique.hex()
        self.inbox: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.listener: socket.socket | None = None
        self.data: socket.socket | None = None
        self.sent = 0
        self.total = 0

    def push(self, item) -> None:
        self.inbox.put(item)
        if item[0] == "ctrl" and item[1] == CANCEL:
            self.stop.set()
            self._close_data()

    def cancel(self) -> None:
        self.stop.set()
        try:
            self.control(self.unique, CANCEL)
        except Exception:
            pass
        self._close_data()

    def run(self) -> None:
        try:
            self._transfer()
            self.events.put(("file_done", self.id, [str(path) for path in self.paths]))
        except Exception as exc:
            text = "Передача отменена" if self.stop.is_set() else (str(exc) or "Не удалось отправить файл")
            self.events.put(("file_fail", self.id, text))
        finally:
            self._close()

    def _transfer(self) -> None:
        self.total = sum(path.stat().st_size for path in self.paths)
        self.listener, port = listen_socket()
        proxy_host = self.proxy_host if self.proxy_port else ""
        self.ask(self.unique, len(self.paths), self.total, self.paths[0].name, self.local_ip, port, proxy_host, self.proxy_port)
        self.events.put(("file_state", self.id, "wait", "Ожидание ответа…"))
        reply = self._wait_reply(600)
        if reply is None:
            raise RuntimeError("Собеседник не ответил на отправку файла")
        code, host, peer_port = reply
        if code != ACCEPT:
            raise RuntimeError(REPLY_TEXT.get(code, "Передача отклонена"))
        self.peer = (host, int(peer_port or 0))
        self.control(self.unique, READY)
        sock, how = self._accept_or_signal(20)
        if how == "direct":
            self.data = sock
            self._push(sock, hello_first=False)
            return
        if how == "reverse" and self.peer[0] and self.peer[1]:
            sock = socket.create_connection(self.peer, 10)
            self.data = sock
            self._push(sock, hello_first=True)
            return
        if self.proxy_host and self.proxy_port and how in ("proxy", "timeout", "reverse"):
            if how != "proxy":
                self.control(self.unique, TRY_PROXY)
            sock = socket.create_connection((self.proxy_host, int(self.proxy_port)), 10)
            self.data = sock
            self._push(sock, hello_first=True)
            return
        raise RuntimeError("Собеседник не подключился для приёма файла")

    def _push(self, sock: socket.socket, hello_first: bool) -> None:
        link = Link(sock, self.stop)
        if hello_first:
            link.send(lambda seq: P.pkt_ft_hello(seq, self.my_account, self.unique))
        while True:
            _typ, sub, _ident, payload = link.next_packet()
            if sub == 0x101:
                raise RuntimeError("Собеседник сообщил об ошибке передачи")
            if sub == 0x102:
                if not hello_first:
                    link.send(lambda seq: P.pkt_ft_hello(seq, self.my_account, self.unique))
                break
        for index, path in enumerate(self.paths, start=1):
            last_file = index == len(self.paths)
            size = path.stat().st_size
            link.send(lambda seq, path=path, size=size: P.pkt_ft_header(seq, self.my_account, self.unique, size, path.name))
            resume = 0
            while True:
                _typ, sub, _ident, payload = link.next_packet()
                if sub == 0x102:
                    continue
                if sub == 0x101:
                    raise RuntimeError("Собеседник сообщил об ошибке передачи")
                if sub == 0x104:
                    resume = P.take_u64(P.parse_wtlds(payload).get(3, b"")) or 0
                    break
            with path.open("rb") as handle:
                handle.seek(min(resume, size))
                sent = min(resume, size)
                if sent >= size:
                    link.send(lambda seq, last_file=last_file: P.pkt_ft_data(seq, self.my_account, self.unique, last_file, True, b""))
                    continue
                while sent < size:
                    blob = handle.read(CHUNK)
                    if not blob:
                        break
                    sent += len(blob)
                    done = sent >= size
                    link.send(lambda seq, blob=blob, last_file=last_file, done=done: P.pkt_ft_data(seq, self.my_account, self.unique, last_file, done, blob))
                    self.sent += len(blob)
                    self._progress()

    def _progress(self) -> None:
        now = time.time()
        if self.sent < self.total and now - getattr(self, "_tick", 0) < 0.25:
            return
        self._tick = now
        self.events.put(("file_progress", self.id, self.sent, self.total))

    def _wait_reply(self, timeout: float):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.stop.is_set():
                raise RuntimeError("Передача отменена")
            try:
                item = self.inbox.get(timeout=0.3)
            except queue.Empty:
                continue
            if item[0] == "reply":
                return item[1], item[2], item[3]
            if item[0] == "ctrl" and item[1] == CANCEL:
                raise RuntimeError("Собеседник отменил передачу")
        return None

    def _accept_or_signal(self, timeout: float):
        if self.listener is None:
            return None, "timeout"
        self.listener.settimeout(0.4)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.stop.is_set():
                raise RuntimeError("Передача отменена")
            try:
                conn, _addr = self.listener.accept()
                return conn, "direct"
            except socket.timeout:
                pass
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                continue
            if item[0] != "ctrl":
                continue
            if item[1] == CANCEL:
                raise RuntimeError("Собеседник отменил передачу")
            if item[1] == TRY_REVERSE:
                return None, "reverse"
            if item[1] == TRY_PROXY:
                return None, "proxy"
        return None, "timeout"

    def _close_data(self) -> None:
        sock = self.data
        self.data = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _close(self) -> None:
        self._close_data()
        sock = self.listener
        self.listener = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
