"""Сессия OBIMP: вход, список контактов, сообщения, присутствие."""

from __future__ import annotations

import queue
import socket
import ssl
import threading
import time
from typing import Any

from bimoid_gko import protocol as P


class Session(threading.Thread):
    def __init__(self, host: str, port: int, account: str, password: str, status: int = 0, use_ssl: bool = False, status_desc: str = ""):
        super().__init__(name="bimoid-session", daemon=True)
        self.host = host.strip()
        self.port = 7033 if use_ssl else int(port)
        self.use_ssl = bool(use_ssl)
        self.account = account.strip()
        self.password = password
        self.status = status
        self.status_desc = status_desc or ""
        self.ft_enabled = True
        self.proxy_host = ""
        self.proxy_port = 0
        self.events: queue.Queue[tuple] = queue.Queue()
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._seq = 0
        self._stop = threading.Event()
        self._user_stop = False
        self._online = False
        self._auth_failed = False
        self._last_rx = 0.0
        self._last_ping = 0.0
        self._ops: dict[int, tuple] = {}
        self._op_n = int(time.time()) & 0x7FFFFFFF
        self._attempt = 0
        self._login_at = 0.0
        self._hello_at = 0.0
        self.auto_reconnect = True
        self._ever_online = False
        self._offline_pending = False

    def stop(self) -> None:
        self._user_stop = True
        self._stop.set()
        self._close()

    def set_status(self, status: int, desc: str | None = None) -> None:
        self.status = status
        if desc is not None:
            self.status_desc = desc
        if self._online:
            self._tx(lambda seq: P.pkt_status(seq, self.status, self.status_desc))

    def local_ip(self) -> str:
        with self._lock:
            sock = self._sock
        if sock is not None:
            try:
                ip = sock.getsockname()[0]
                if ip and ip != "0.0.0.0":
                    return ip
            except OSError:
                pass
        return "127.0.0.1"

    def file_answer(self, account: str, unique: bytes, code: int, host: str, port: int) -> None:
        if self._online:
            self._tx(lambda seq: P.pkt_file_answer(seq, account, unique, code, host, port))

    def file_control(self, account: str, unique: bytes, code: int) -> None:
        if self._online:
            self._tx(lambda seq: P.pkt_file_control(seq, account, unique, code))

    def file_ask(self, account: str, unique: bytes, count: int, total: int, name: str, host: str, port: int, proxy_host: str, proxy_port: int) -> None:
        if self._online:
            self._tx(lambda seq: P.pkt_file_ask(seq, account, unique, count, total, name, host, port, proxy_host, proxy_port))

    def send_message(self, account: str, text: str, tid: int = -1, uid: int | None = None) -> int | None:
        if not self._online:
            return None
        if uid is None:
            uid = int(time.time() * 1000) & 0x7FFFFFFF
        sent = self._tx(lambda seq: P.pkt_message(seq, uid, account, text, tid, True))
        return uid if sent else None

    def send_typing(self, account: str, value: int, tid: int = -1) -> None:
        if self._online:
            self._tx(lambda seq: P.pkt_typing(seq, account, 1 if value else 2, tid))

    def send_report(self, account: str, uid: int) -> bool:
        return bool(self._tx(lambda seq: P.pkt_report(seq, account, uid)))

    def auth_reply(self, account: str, code: int, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_auth_reply(seq, account, code, tid))

    def auth_request(self, account: str, reason: str, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_auth_req(seq, account, reason, tid))

    def request_details(self, account: str, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_details(seq, account, 2, tid))

    def request_own_details(self) -> None:
        self._tx(lambda seq: P.pkt_details(seq, self.account, 1))

    def update_details(self, info: dict) -> None:
        self._tx(lambda seq: P.pkt_details_update(seq, self.account, info))

    def request_avatar(self, avatar_hash: bytes, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_avatar_req(seq, avatar_hash, tid))

    def set_avatar(self, image_data: bytes, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_avatar_set(seq, image_data, tid))

    def delete_avatar(self, tid: int = -1) -> None:
        self._tx(lambda seq: P.pkt_avatar_del(seq, tid))

    def transport_settings(self, transport_id: int, password: str, host: str, port: int, settings: bytes) -> None:
        self._tx(lambda seq: P.pkt_tp_settings(seq, transport_id, password, host, port, settings, 0))

    def transport_online(self, transport_id: int, status: int = 0) -> None:
        self._tx(lambda seq: P.pkt_tp_manage(seq, transport_id, 1, status))

    def search(self, account: str, nick: str, first: str, last: str, city: str, online: bool) -> None:
        self._tx(lambda seq: P.pkt_search(seq, account, nick, first, last, city, online))

    def add_contact(self, account: str, name: str, group_id: int) -> None:
        op = self._next_op()
        self._ops[op] = ("add_contact", account, name, group_id, -1)
        self._tx(lambda seq: P.pkt_add_contact(seq, op, account, name, group_id, -1))

    def _patch(self, contact: dict, **changes: Any) -> dict:
        data = {
            "item_id": contact["item_id"],
            "account": contact["account"],
            "name": contact["name"],
            "group_id": contact["group_id"],
            "privacy": contact.get("privacy", 0),
            "auth": contact.get("auth", False),
            "general": contact.get("general", False),
            "tid": contact.get("tid", -1),
        }
        data.update(changes)
        return data

    def rename_contact(self, contact: dict, name: str) -> None:
        data = self._patch(contact, name=name)
        op = self._next_op()
        self._ops[op] = ("patch", data)
        self._tx(lambda seq: P.pkt_modify_contact(seq, op, data["item_id"], data["account"], data["name"], data["group_id"], data["privacy"], data["auth"], data["general"], data["tid"]))

    def move_contact(self, contact: dict, group_id: int) -> None:
        data = self._patch(contact, group_id=group_id)
        op = self._next_op()
        self._ops[op] = ("patch", data)
        self._tx(lambda seq: P.pkt_modify_contact(seq, op, data["item_id"], data["account"], data["name"], data["group_id"], data["privacy"], data["auth"], data["general"], data["tid"]))

    def set_privacy(self, contact: dict, privacy: int) -> None:
        data = self._patch(contact, privacy=privacy)
        op = self._next_op()
        self._ops[op] = ("patch", data)
        self._tx(lambda seq: P.pkt_modify_contact(seq, op, data["item_id"], data["account"], data["name"], data["group_id"], data["privacy"], data["auth"], data["general"], data["tid"]))

    def delete_contact(self, contact: dict) -> None:
        op = self._next_op()
        self._ops[op] = ("del", contact["item_id"])
        self._tx(lambda seq: P.pkt_remove_item(seq, op, contact["item_id"]))

    def add_group(self, name: str) -> None:
        op = self._next_op()
        self._ops[op] = ("add_group", name)
        self._tx(lambda seq: P.pkt_add_group(seq, op, name, 0))

    def rename_group(self, item_id: int, name: str) -> None:
        op = self._next_op()
        self._ops[op] = ("mod_group", item_id, name)
        self._tx(lambda seq: P.pkt_modify_group(seq, op, item_id, name, 0))

    def delete_group(self, item_id: int) -> None:
        op = self._next_op()
        self._ops[op] = ("del", item_id)
        self._tx(lambda seq: P.pkt_remove_item(seq, op, item_id))

    def run(self) -> None:
        while not self._stop.is_set():
            error = ""
            try:
                self._session()
            except Exception as exc:
                error = str(exc) or exc.__class__.__name__
            was_online = self._online or self._ever_online
            self._online = False
            self._login_at = 0.0
            self._hello_at = 0.0
            if self._user_stop or self._stop.is_set() or self._auth_failed:
                break
            if not was_online:
                self._fail("Не удалось подключиться к серверу" + (f": {error}" if error else ""))
                break
            if not self.auto_reconnect:
                break
            self._attempt += 1
            delay = min(60, 2 ** min(self._attempt, 6))
            self._emit("reconnecting", self._attempt, delay)
            if self._stop.wait(delay):
                break
        if not self._auth_failed:
            self._emit("lost", "Отключено")
        self._close()

    def _session(self) -> None:
        host, port = self.host, self.port
        redirects = 0
        while not self._stop.is_set():
            if self.use_ssl:
                port = 7033
            self._emit("status", f"Подключение к {host}:{port}…")
            sock = socket.create_connection((host, port), timeout=12)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if self.use_ssl:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
                sock = context.wrap_socket(sock, server_hostname=host)
            sock.settimeout(1.0)
            with self._lock:
                self._sock = sock
                self._seq = 0
            self._last_rx = time.time()
            self._last_ping = time.time()
            self._hello_at = time.time()
            self._offline_pending = False
            self._tx(lambda seq: P.pkt_hello(seq, self.account))
            try:
                jump = self._read_loop(sock)
            finally:
                self._close()
            if not jump:
                return
            host, port = jump
            redirects += 1
            if redirects > 3:
                self._fail("Сервер слишком часто перенаправляет")
                return
            self.port = port
            self.host = host

    def _read_loop(self, sock: socket.socket) -> tuple[str, int] | None:
        buf = bytearray()
        stage = "hello"
        while not self._stop.is_set():
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                self._housekeep()
                continue
            except OSError:
                return None
            if not chunk:
                return None
            buf.extend(chunk)
            while True:
                try:
                    pkt = P.pop_packet(buf)
                except ValueError as exc:
                    self._fail(str(exc))
                    return None
                if pkt is None:
                    break
                self._last_rx = time.time()
                jump = self._on_packet(stage, *pkt)
                if jump == "online":
                    stage = "online"
                elif isinstance(jump, tuple):
                    return jump
        return None

    def _housekeep(self) -> None:
        now = time.time()
        if self._online and now - self._last_ping > 45:
            self._last_ping = now
            self._tx(lambda seq: P.pkt_ping(seq))
        if self._online and now - self._last_rx > 150:
            self._close()
        elif self._login_at and not self._online and now - self._login_at > 25:
            self._fail("Сервер не прислал список контактов")
        elif self._hello_at and not self._login_at and now - self._hello_at > 20:
            self._fail("Сервер не отвечает на вход")

    def _on_packet(self, stage: str, typ: int, sub: int, ident: int, payload: bytes) -> Any:
        if typ == 0x1 and sub == 0x6:
            self._tx(lambda seq: P.pkt_pong(seq))
            return None
        if typ == 0x1 and sub == 0x5:
            code = P.take_u16(P.parse_wtlds(payload).get(1, b"")) or 0
            text = "Отключено сервером: " + P.BYE_REASONS.get(code, f"код {code}")
            if code in (2, 3, 10):
                self._fail(text)
            else:
                self._emit("dropped", text)
                self._close()
            return None
        if stage == "hello" and typ == 0x1 and sub == 0x2:
            return self._on_hello(payload)
        if stage == "hello" and typ == 0x1 and sub == 0x4:
            return self._on_login(payload)
        if not self._online and stage != "online":
            return None
        try:
            self._dispatch(typ, sub, ident, payload)
        except Exception as exc:
            self._emit("log", f"пакет {typ:#x}/{sub:#x}: {exc}")
        return None

    def _on_hello(self, payload: bytes) -> Any:
        tlds = P.parse_wtlds(payload)
        if 1 in tlds:
            code = P.take_u16(tlds[1]) or 0
            self._fail(P.HELLO_ERRORS.get(code, f"Ошибка входа ({code})"))
            return None
        if 3 in tlds and 4 in tlds:
            host = P.utf(tlds[3]).strip()
            port = P.take_u32(tlds[4]) or P.PORT
            if host:
                self._emit("status", f"Переход на {host}:{port}…")
                return (host, port)
        if 2 in tlds:
            key = P.utf(tlds[2])
            self._tx(lambda seq: P.pkt_login_md5(seq, self.account, self.password, key))
            self._emit("status", "Проверка пароля…")
            return None
        if 3 in tlds:
            self._tx(lambda seq: P.pkt_login_plain(seq, self.account, self.password))
            self._emit("status", "Проверка пароля…")
            return None
        self._fail("Некорректный ответ сервера")
        return None

    def _on_login(self, payload: bytes) -> Any:
        tlds = P.parse_wtlds(payload)
        if 1 in tlds:
            code = P.take_u16(tlds[1]) or 0
            self._fail(P.HELLO_ERRORS.get(code, f"Ошибка входа ({code})"))
            return None
        self._login_at = time.time()
        self._hello_at = 0.0
        self._emit("status", "Загрузка контактов…")
        self._on_login_fixed_send()
        return "online"

    def _dispatch(self, typ: int, sub: int, ident: int, payload: bytes) -> None:
        if typ == 0x2 and sub == 0x2:
            tlds = P.parse_wtlds(payload)
            count = P.take_u32(tlds.get(9, b"")) or 0
            if count:
                self._tx(lambda seq: P.pkt_empty(seq, 2, 0x10))
            return
        if typ == 0x2 and sub == 0x4:
            contacts, groups = P.parse_roster(payload)
            people = [item for item in contacts if item.get("kind") != "transport"]
            transports = [item for item in contacts if item.get("kind") == "transport"]
            self._tx(lambda seq: P.pkt_caps(seq))
            self._tx(lambda seq: P.pkt_status(seq, self.status, self.status_desc))
            self._tx(lambda seq: P.pkt_empty(seq, 3, 5))
            self._tx(lambda seq: P.pkt_details(seq, self.account, 1))
            self._online = True
            self._ever_online = True
            self._attempt = 0
            self._login_at = 0.0
            self._emit("roster", people, groups)
            self._emit("transports", transports)
            self._emit("ready")
            if self._offline_pending:
                self._offline_pending = False
                self._tx(lambda seq: P.pkt_empty(seq, 4, 3))
            return
        if typ == 0x4 and sub == 0x2:
            count = P.take_u32(P.parse_wtlds(payload).get(3, b"")) or 0
            if count:
                if self._online:
                    self._tx(lambda seq: P.pkt_empty(seq, 4, 3))
                else:
                    self._offline_pending = True
            return
        if typ == 0x4 and sub == 0x4:
            self._tx(lambda seq: P.pkt_empty(seq, 4, 5))
            return
        if typ == 0x2 and sub == 0x11:
            self._tx(lambda seq: P.pkt_empty(seq, 2, 0x12))
            return
        if typ == 0x2 and sub == 0x13:
            info = P.parse_item_operation(payload)
            if info:
                self._emit("item", info)
            return
        if typ == 0x2 and sub in (0x8, 0xA, 0xC):
            self._on_roster_result(sub, ident, payload)
            return
        if typ == 0x2 and sub == 0xD:
            self._emit_auth("auth_req", payload)
            return
        if typ == 0x2 and sub == 0xE:
            self._emit_auth("auth_reply", payload)
            return
        if typ == 0x2 and sub == 0xF:
            self._emit_auth("auth_revoke", payload)
            return
        if typ == 0x3 and sub == 0x6:
            self._emit_presence(payload)
            return
        if typ == 0x3 and sub == 0x7:
            tlds = P.parse_wtlds(payload)
            account = P.utf(tlds.get(1, b""))
            tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
            self._emit("offline", account, -1 if tid is None else tid)
            return
        if typ == 0x4 and sub == 0x7:
            self._on_message(payload)
            return
        if typ == 0x4 and sub == 0x8:
            uid = P.take_u32(P.parse_wtlds(payload).get(2, b""))
            if uid is not None:
                self._emit("delivered", uid)
            return
        if typ == 0x4 and sub == 0x9:
            self._on_typing(payload)
            return
        if typ == 0x5 and sub == 0x4:
            self._on_details(ident, payload)
            return
        if typ == 0x5 and sub == 0x6:
            code = P.take_u16(P.parse_wtlds(payload).get(1, b"")) or 0
            self._emit("details_saved", code)
            return
        if typ == 0x8 and sub == 0x2:
            self._on_tp_params(payload)
            return
        if typ == 0x8 and sub == 0x3:
            self._on_tp_ready(payload)
            return
        if typ == 0x8 and sub == 0x5:
            self._on_tp_saved(payload)
            return
        if typ == 0x8 and sub == 0x7:
            self._on_tp_info(payload)
            return
        if typ == 0x8 and sub == 0x8:
            tlds = P.parse_wtlds(payload)
            text = " ".join(P.utf(v) for k, v in tlds.items() if k >= 2 and v and v[:1] not in (b"\x00", b"\x01"))
            if text.strip():
                self._emit("error", text.strip())
            return
        if typ == 0x5 and sub == 0x8:
            self._on_search(payload)
            return
        if typ == 0x6 and sub == 0x2:
            return
        if typ == 0x6 and sub == 0x4:
            tlds = P.parse_wtlds(payload)
            code = P.take_u16(tlds.get(1, b"")) or 0
            h_bin = tlds.get(2, b"")
            data = tlds.get(3, b"")
            tid = P.take_u32(tlds.get(0x1001, b"")) if 0x1001 in tlds else -1
            if tid is None:
                tid = -1
            if code == 0 and len(h_bin) == 16 and data:
                self._emit("avatar_data", h_bin.hex(), data, tid)
            else:
                self._emit("avatar_fail", h_bin.hex() if len(h_bin) == 16 else "")
            return
        if typ == 0x6 and sub == 0x6:
            tlds = P.parse_wtlds(payload)
            code = P.take_u16(tlds.get(1, b"")) or 0
            self._emit("avatar_saved", code)
            return
        if typ == 0x7 and sub == 0x2:
            self._on_ft_params(payload)
            return
        if typ == 0x7 and sub == 0x3:
            self._on_file_offer(payload)
            return
        if typ == 0x7 and sub == 0x4:
            self._on_file_reply(payload)
            return
        if typ == 0x7 and sub == 0x5:
            self._on_file_control(payload)
            return

    def _on_login_fixed_send(self) -> None:
        # Возможность 0x0006 должна быть объявлена до запроса списка,
        # иначе сервер пришлёт присутствие без хеша фото.
        for typ, sub in ((2, 1), (4, 1), (7, 1), (8, 1), (6, 1)):
            self._tx(lambda seq, typ=typ, sub=sub: P.pkt_empty(seq, typ, sub))
        self._tx(lambda seq: P.pkt_caps(seq))
        self._tx(lambda seq: P.pkt_empty(seq, 2, 3))

    def _on_roster_result(self, sub: int, ident: int, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        code = P.take_u16(tlds.get(1, b"")) or 0
        op = self._ops.pop(ident, None)
        if code != 0:
            table = {0x8: P.ADD_ERRORS, 0xA: P.DEL_ERRORS, 0xC: P.UPD_ERRORS}[sub]
            self._emit("error", table.get(code, f"Операция отклонена ({code})"))
            return
        new_id = P.take_u32(tlds.get(2, b""))
        self._emit("op_ok", op, new_id)

    def _emit_auth(self, kind: str, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        account = P.utf(tlds.get(1, b""))
        tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
        extra = ""
        code = 0
        if kind == "auth_reply":
            code = P.take_u16(tlds.get(2, b"")) or 0
        else:
            extra = P.utf(tlds.get(2, b""))
        self._emit(kind, account, -1 if tid is None else tid, extra, code)

    def _emit_presence(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        account = P.utf(tlds.get(1, b""))
        status = P.take_u32(tlds.get(2, b""))
        if status is None:
            return
        if status >= 0x80000000:
            status = -1
        tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
        client = P.utf(tlds[8]) if 8 in tlds else ""
        desc = P.utf(tlds[5]) if 5 in tlds else ""
        avatar_hash = ""
        if 0xC in tlds and len(tlds[0xC]) == 16:
            avatar_hash = tlds[0xC].hex()
        self._emit("presence", account, -1 if tid is None else tid, status, client, desc, avatar_hash)

    def _on_message(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        account = P.utf(tlds.get(1, b""))
        if not account or 2 not in tlds or 4 not in tlds:
            return
        uid = P.take_u32(tlds[2]) or 0
        mtype = P.take_u32(tlds.get(3, b"")) or 1
        text = P.utf(tlds[4]) if mtype == 1 else "Сообщение в неподдерживаемом формате"
        tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
        offline = 7 in tlds
        when = P.take_time(tlds[8]) if offline and 8 in tlds else None
        self._emit(
            "message", account, -1 if tid is None else tid, text, uid,
            when or int(time.time()), offline, 5 in tlds,
        )

    def _on_typing(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        account = P.utf(tlds.get(1, b""))
        if not account:
            return
        kind = P.take_u32(tlds.get(2, b""))
        value = P.take_u32(tlds[3]) if 3 in tlds else None
        # Штатный клиент: тип уведомления 1, значение 1 — печатает, 2 — перестал.
        # Если значения нет, сам тип 1 уже значит «печатает».
        if kind == 1 and value is None:
            active = True
        elif kind == 1:
            active = value == 1
        elif value == 1:
            active = True
        elif kind in (0, 2) or value in (0, 2):
            active = False
        else:
            return
        tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
        self._emit("typing", account, -1 if tid is None else tid, active)

    def _on_details(self, ident: int, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        code = P.take_u16(tlds.get(1, b""))
        if code not in (None, 0):
            if ident == 2:
                self._emit("details_fail", P.utf(tlds.get(2, b"")), P.DETAILS_ERRORS.get(code, "Сведения недоступны"))
            return
        info = P.parse_details(tlds)
        info["gender_code"] = info["gender"]
        info["gender"] = P.GENDER.get(info["gender_code"], "")
        if ident == 1:
            if info["nick"]:
                self._emit("nick", info["nick"])
            self._emit("own_details", info)
        elif ident == 2:
            self._emit("details", info)

    def _on_search(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        code = P.take_u16(tlds.get(1, b"")) or 0
        if code != 0:
            self._emit("search_end", P.SEARCH_ERRORS.get(code, "Поиск не выполнен"))
            return
        row = {
            "account": P.utf(tlds[2]) if 2 in tlds else "",
            "nick": P.utf(tlds[3]) if 3 in tlds else "",
            "first": P.utf(tlds[4]) if 4 in tlds else "",
            "last": P.utf(tlds[5]) if 5 in tlds else "",
        }
        if row["account"] or row["nick"]:
            self._emit("search_row", row)
        if 9 in tlds:
            self._emit("search_end", "")

    def _on_tp_params(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        limit = P.take_u32(tlds.get(1, b"")) or 0
        blob = tlds.get(2, b"")
        catalog = []
        if len(blob) >= 4:
            import struct
            count = struct.unpack_from(">I", blob, 0)[0]
            pos = 4
            for _ in range(min(count, 32)):
                if pos + 20 > len(blob):
                    break
                uuid = blob[pos:pos + 16].hex()
                pos += 16
                length = struct.unpack_from(">I", blob, pos)[0]
                pos += 4
                fields = P.parse_stlds(blob[pos:pos + length])
                pos += length
                catalog.append({
                    "uuid": uuid,
                    "name": P.utf(fields.get(1, b"")) or "Транспорт",
                    "short": P.utf(fields.get(2, b"")),
                    "account_title": P.utf(fields.get(3, b"")) or "Учётная запись",
                    "host": P.utf(fields.get(4, b"")),
                    "port": P.take_u32(fields.get(5, b"")) or 0,
                })
        self._emit("tp_catalog", limit, catalog)

    def _on_tp_ready(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        tid = P.take_u32(tlds.get(1, b""))
        if tid is None:
            return
        self._emit("tp_ready", tid, tlds.get(2, b""))

    def _on_tp_saved(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        code = P.take_u16(tlds.get(2, b"")) or 0
        tid = P.take_u32(tlds.get(1, b"")) or 0
        self._emit("tp_saved", tid, code)

    def _on_tp_info(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        tid = P.take_u32(tlds.get(1, b"")) or 0
        code = P.take_u16(tlds.get(2, b"")) or 0
        self._emit("tp_info", tid, code)

    def _on_ft_params(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        if 5 in tlds:
            self.ft_enabled = bool(tlds[5][:1] == b"\x01")
        if 6 in tlds and tlds[6][:1] == b"\x01":
            self.proxy_host = P.utf(tlds.get(7, b""))
            self.proxy_port = P.take_u32(tlds.get(8, b"")) or 0
        self._emit("ft_params", self.ft_enabled, self.proxy_host, self.proxy_port)

    def _on_file_offer(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        account = P.utf(tlds.get(1, b""))
        unique = tlds.get(2, b"")[:8]
        if not account or len(unique) < 8:
            return
        tid = P.take_u32(tlds[0x1001]) if 0x1001 in tlds else -1
        proxy_host = P.utf(tlds[8]) if 8 in tlds else self.proxy_host
        proxy_port = P.take_u32(tlds.get(9, b"")) or 0 if 9 in tlds else self.proxy_port
        self._emit(
            "file_offer",
            account,
            -1 if tid is None else tid,
            unique,
            P.take_u32(tlds.get(3, b"")) or 1,
            P.take_u64(tlds.get(4, b"")) or 0,
            P.utf(tlds.get(5, b"")) or "файл",
            P.utf(tlds[6]) if 6 in tlds else "",
            P.take_u32(tlds.get(7, b"")) or 0,
            proxy_host,
            proxy_port,
        )

    def _on_file_reply(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        unique = tlds.get(2, b"")[:8]
        if len(unique) < 8:
            return
        self._emit(
            "file_reply",
            unique,
            P.take_u16(tlds.get(3, b"")) or 0,
            P.utf(tlds.get(4, b"")),
            P.take_u32(tlds.get(5, b"")) or 0,
        )

    def _on_file_control(self, payload: bytes) -> None:
        tlds = P.parse_wtlds(payload)
        unique = tlds.get(2, b"")[:8]
        if len(unique) < 8:
            return
        self._emit("file_control", unique, P.take_u16(tlds.get(3, b"")) or 0)

    def _fail(self, text: str) -> None:
        self._auth_failed = True
        self._stop.set()
        self._emit("auth_fail", text)
        self._close()

    def _emit(self, *item: Any) -> None:
        self.events.put(item)

    def _tx(self, factory) -> bool:
        failed = False
        sent = False
        with self._lock:
            packet = factory(self._seq)
            self._seq += 1
            sock = self._sock
            if sock is not None:
                try:
                    sock.sendall(packet)
                    sent = True
                except OSError:
                    failed = True
        if failed:
            self._close()
        return sent

    def _next_op(self) -> int:
        self._op_n = (self._op_n + 1) & 0x7FFFFFFF
        return self._op_n

    def _close(self) -> None:
        with self._lock:
            sock = self._sock
            self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
