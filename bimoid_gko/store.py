"""Настройки, автозапуск и локальная база переписки."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "bimoid-gko"
DATA_DIR = Path.home() / ".local" / "share" / "bimoid-gko"
AVATARS_DIR = DATA_DIR / "avatars"
CONFIG_PATH = CONFIG_DIR / "config.json"
SYSTEM_AUTOSTART = Path("/etc/xdg/autostart/bimoid-gko.desktop")
USER_AUTOSTART = Path.home() / ".config" / "autostart" / "bimoid-gko.desktop"


def get_avatar_path(avatar_hash: str) -> Path | None:
    if not avatar_hash:
        return None
    p = AVATARS_DIR / f"{avatar_hash.lower()}.png"
    return p if p.is_file() else None


def save_avatar(avatar_hash: str, data: bytes) -> Path:
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    p = AVATARS_DIR / f"{avatar_hash.lower()}.png"
    p.write_bytes(data)
    return p


_account_avatar_map: dict[str, str] = {}
_MAP_LOADED = False


def _load_avatar_map() -> None:
    global _MAP_LOADED
    if _MAP_LOADED:
        return
    _MAP_LOADED = True
    map_file = DATA_DIR / "avatar_map.json"
    if map_file.is_file():
        try:
            _account_avatar_map.update(json.loads(map_file.read_text(encoding="utf-8")))
        except Exception:
            pass


def set_account_avatar_hash(account: str, avatar_hash: str) -> None:
    _load_avatar_map()
    acc = (account or "").lower()
    if not acc:
        return
    if not avatar_hash:
        _account_avatar_map.pop(acc, None)
    else:
        _account_avatar_map[acc] = avatar_hash.lower()
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "avatar_map.json").write_text(json.dumps(_account_avatar_map, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def get_account_avatar_path(account: str) -> Path | None:
    _load_avatar_map()
    h = _account_avatar_map.get((account or "").lower())
    if h:
        return get_avatar_path(h)
    return None


AUTOSTART_TEXT = """[Desktop Entry]
Type=Application
Version=1.0
Name=Bimoid
Comment=Автозапуск клиента Bimoid
Exec=bimoid-gko --autostart
Icon=bimoid-gko
Terminal=false
X-GNOME-Autostart-enabled=true
X-KDE-autostart-after=panel
"""

DEFAULTS = {
    "server": "",
    "port": 7023,
    "ssl": False,
    "login": "",
    "remember": True,
    "autologin": False,
    "away_enabled": True,
    "away_min": 10,
    "lock_status": True,
    "quiet_popups": True,
    "on_top": True,
    "known_only": True,
    "inactive_only": True,
    "popup_typing": True,
    "send_typing": True,
    "history_service": False,
    "recent_count": 6,
    "volume": 100,
    "sound_message": True,
    "sound_online": True,
    "sound_offline": True,
    "sound_service": True,
    "replies": "Привет\nПока",
    "status": 0,
    "notify": True,
    "notify_persistent": False,
    "sound": True,
    "preview": True,
    "start_hidden": True,
    "show_offline": True,
    "enter_sends": False,
    "app_icon": "bubble",
    "file_keep_months": 3,
    "folder_warn_gb": 5,
    "check_updates": True,
}


class Config(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.update(data)
        except (OSError, ValueError):
            pass

    @property
    def password(self) -> str:
        raw = self.get("secret", "")
        if not raw:
            return self.get("password", "")
        try:
            return base64.b64decode(raw.encode("ascii")).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return ""

    @password.setter
    def password(self, value: str) -> None:
        self.pop("password", None)
        self["secret"] = base64.b64encode(value.encode("utf-8")).decode("ascii") if value else ""

    def save(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(self, ensure_ascii=False, indent=2))
        os.chmod(tmp, 0o600)
        tmp.replace(CONFIG_PATH)


def desktop_dir() -> Path | None:
    dirs = Path.home() / ".config" / "user-dirs.dirs"
    try:
        for line in dirs.read_text(encoding="utf-8").splitlines():
            if line.startswith("XDG_DESKTOP_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                return Path(value.replace("$HOME", str(Path.home())))
    except OSError:
        pass
    for name in ("Рабочий стол", "Desktop"):
        path = Path.home() / name
        if path.is_dir():
            return path
    return None


def ensure_desktop_shortcut() -> None:
    source = Path("/usr/share/applications/bimoid-gko.desktop")
    if not source.exists():
        return
    target_dir = desktop_dir()
    if target_dir is None:
        return
    target = target_dir / "bimoid-gko.desktop"
    marker = CONFIG_DIR / "desktop-shortcut"
    if target.is_file() and marker.exists():
        return
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        os.chmod(target, 0o755)
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        marker.touch()
    except OSError:
        pass


def autostart_enabled() -> bool:
    if USER_AUTOSTART.exists():
        text = USER_AUTOSTART.read_text(encoding="utf-8", errors="replace")
        return "Hidden=true" not in text
    return SYSTEM_AUTOSTART.exists()


def launcher_exec() -> str:
    """Программа в домашней папке важнее общесистемной."""
    user_bin = Path.home() / ".local" / "bin" / "bimoid-gko"
    if user_bin.is_file():
        return str(user_bin)
    return "bimoid-gko"


def autostart_desktop(hidden: bool = False) -> str:
    text = AUTOSTART_TEXT.replace("Exec=bimoid-gko --autostart", f"Exec={launcher_exec()} --autostart")
    if hidden:
        text += "Hidden=true\n"
    return text


def set_autostart(enabled: bool) -> None:
    USER_AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    if enabled:
        USER_AUTOSTART.write_text(autostart_desktop(), encoding="utf-8")
    else:
        USER_AUTOSTART.write_text(autostart_desktop(hidden=True), encoding="utf-8")


class History:
    """Локальная база сообщений на этом компьютере. Повтор одного uid не пишется второй раз."""

    def __init__(self, login: str):
        safe = "".join(ch if ch.isalnum() or ch in "._-@" else "_" for ch in login.lower()) or "account"
        self.root = DATA_DIR / "history" / safe
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.root / "messages.sqlite"), check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                peer TEXT NOT NULL,
                tid INTEGER NOT NULL,
                uid INTEGER,
                mine INTEGER NOT NULL,
                kind TEXT NOT NULL,
                body TEXT NOT NULL,
                ts INTEGER NOT NULL,
                delivered INTEGER NOT NULL DEFAULT 0
            )"""
        )
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS messages_uid ON messages(peer, tid, uid, mine) WHERE uid IS NOT NULL AND kind = 'msg'")
        cols = {row[1] for row in self.db.execute("PRAGMA table_info(messages)")}
        if "fid" not in cols:
            self.db.execute("ALTER TABLE messages ADD COLUMN fid TEXT")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS messages_fid ON messages(peer, tid, fid) WHERE fid IS NOT NULL")
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS pending_ack (
                peer TEXT NOT NULL,
                uid INTEGER NOT NULL,
                PRIMARY KEY (peer, uid)
            )"""
        )
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS outbox (
                uid INTEGER PRIMARY KEY,
                peer TEXT NOT NULL,
                tid INTEGER NOT NULL,
                body TEXT NOT NULL
            )"""
        )
        self._import_jsonl()
        self.db.commit()

    def _peer(self, account: str) -> str:
        return account.lower()

    def _import_jsonl(self) -> None:
        if self.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]:
            return
        for path in sorted(self.root.glob("*.jsonl")):
            stem = path.stem
            if "~" in stem:
                peer, tid_s = stem.rsplit("~", 1)
                tid = int(tid_s) if tid_s.lstrip("-").isdigit() else -1
            else:
                peer, tid = stem, -1
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    self.append(peer, tid, row)

    def append(self, account: str, tid: int, record: dict) -> bool:
        kind = record.get("kind") or "msg"
        peer = self._peer(account)
        uid = record.get("uid")
        # Нулевой номер не идентифицирует сообщение. Не теряем следующие входящие.
        if kind == "msg" and not record.get("mine") and uid == 0:
            uid = None
        if kind == "dlv" and uid is not None:
            self.db.execute("UPDATE messages SET delivered = 1 WHERE peer = ? AND tid = ? AND uid = ? AND mine = 1", (peer, int(tid), int(uid)))
            self.drop_out(int(uid))
            self.db.commit()
            return True
        if kind == "msg" and uid is not None:
            found = self.db.execute(
                "SELECT 1 FROM messages WHERE peer = ? AND tid = ? AND uid = ? AND mine = ? AND kind = 'msg'",
                (peer, int(tid), int(uid), 1 if record.get("mine") else 0),
            ).fetchone()
            if found:
                return False
        self.db.execute(
            "INSERT INTO messages (peer, tid, uid, mine, kind, body, ts, delivered) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (peer, int(tid), None if uid is None else int(uid), 1 if record.get("mine") else 0, kind,
             json.dumps(record, ensure_ascii=False), int(record.get("t") or 0), 1 if record.get("delivered") else 0),
        )
        self.db.commit()
        return True

    def hold_ack(self, account: str, uid: int) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO pending_ack (peer, uid) VALUES (?, ?)",
            (self._peer(account), int(uid)),
        )
        self.db.commit()

    def pending_acks(self, account: str) -> list[int]:
        rows = self.db.execute(
            "SELECT uid FROM pending_ack WHERE peer = ? ORDER BY uid",
            (self._peer(account),),
        ).fetchall()
        return [int(row[0]) for row in rows]

    def uid_taken(self, uid: int) -> bool:
        row = self.db.execute(
            "SELECT 1 FROM messages WHERE uid = ? AND mine = 1 LIMIT 1",
            (int(uid),),
        ).fetchone()
        return row is not None

    def mark_delivered(self, uid: int):
        uid = int(uid)
        row = self.db.execute(
            "SELECT peer, tid FROM messages WHERE uid = ? AND mine = 1 AND kind = 'msg' LIMIT 1",
            (uid,),
        ).fetchone()
        if row is None:
            return None
        peer, tid = row[0], int(row[1])
        self.db.execute(
            "UPDATE messages SET delivered = 1 WHERE peer = ? AND tid = ? AND uid = ? AND mine = 1",
            (peer, tid, uid),
        )
        self.drop_out(uid)
        self.db.commit()
        return peer, tid

    def drop_acks(self, account: str, uids) -> None:
        peer = self._peer(account)
        self.db.executemany(
            "DELETE FROM pending_ack WHERE peer = ? AND uid = ?",
            [(peer, int(uid)) for uid in uids],
        )
        self.db.commit()

    def forget(self, account: str, tid: int, record: dict) -> None:
        peer = self._peer(account)
        tid = int(tid)
        fid = record.get("fid")
        uid = record.get("uid")
        if record.get("kind") == "file" and fid:
            self.db.execute("DELETE FROM messages WHERE peer = ? AND tid = ? AND fid = ?", (peer, tid, str(fid)))
        elif uid is not None:
            self.db.execute(
                "DELETE FROM messages WHERE peer = ? AND tid = ? AND uid = ? AND mine = ?",
                (peer, tid, int(uid), 1 if record.get("mine") else 0),
            )
        else:
            self.db.execute(
                "DELETE FROM messages WHERE peer = ? AND tid = ? AND ts = ? AND kind = ?",
                (peer, tid, int(record.get("t") or 0), record.get("kind") or "msg"),
            )
        self.db.commit()

    def upsert_file(self, account: str, tid: int, record: dict) -> None:
        fid = str(record.get("fid") or "")
        peer = self._peer(account)
        body = json.dumps(record, ensure_ascii=False)
        if not fid:
            self.append(account, tid, record)
            return
        row = self.db.execute("SELECT id FROM messages WHERE peer = ? AND tid = ? AND fid = ?", (peer, int(tid), fid)).fetchone()
        if row:
            self.db.execute(
                "UPDATE messages SET body = ?, ts = ?, mine = ?, kind = 'file' WHERE id = ?",
                (body, int(record.get("t") or 0), 1 if record.get("mine") else 0, row[0]),
            )
        else:
            self.db.execute(
                "INSERT INTO messages (peer, tid, uid, mine, kind, body, ts, delivered, fid) VALUES (?, ?, NULL, ?, 'file', ?, ?, 0, ?)",
                (peer, int(tid), 1 if record.get("mine") else 0, body, int(record.get("t") or 0), fid),
            )
        self.db.commit()

    def received_files(self):
        for (body,) in self.db.execute("SELECT body FROM messages WHERE kind='file' AND mine=0"):
            try:
                record = json.loads(body)
                if record.get("incoming") and record.get("phase") == "done":
                    yield from record.get("paths", [])
            except (ValueError, TypeError, AttributeError):
                continue

    def search_batches(self, query, key=None):
        """Читаем порциями, не удерживая курсор между событиями Qt."""
        needle = query.strip().casefold()
        if not needle:
            return
        before = 2**63 - 1
        scope = " AND peer = ? AND tid = ?" if key else ""
        while True:
            rows = self.db.execute(
                "SELECT id, peer, tid, body, ts, mine FROM messages "
                "WHERE kind = 'msg' AND id < ?" + scope + " ORDER BY id DESC LIMIT 250",
                (before, *key) if key else (before,),
            ).fetchall()
            if not rows:
                return
            before = rows[-1][0]
            hits = []
            for mid, peer, tid, body, ts, mine in rows:
                try:
                    text = json.loads(body).get("text") or ""
                except (ValueError, AttributeError):
                    continue
                pos = text.casefold().find(needle)
                if pos >= 0:
                    excerpt = ("…" if pos > 40 else "") + text[max(0, pos-40):pos+100]
                    hits.append((mid, (peer, tid), ts, mine, " ".join(excerpt.split())))
            yield hits

    def context(self, key, mid):
        result = []
        for clause in ("id <= ? ORDER BY id DESC", "id > ? ORDER BY id ASC"):
            rows = self.db.execute(
                "SELECT id, body, delivered FROM messages WHERE kind = 'msg' "
                "AND peer = ? AND tid = ? AND " + clause + " LIMIT 16", (*key, mid)
            ).fetchall()
            for row_id, body, delivered in rows:
                try:
                    result.append((row_id, dict(json.loads(body), delivered=bool(delivered))))
                except (TypeError, ValueError):
                    continue
        return sorted(result)

    def read(self, account: str, tid: int, limit: int = 300) -> list[dict]:
        rows = self.db.execute(
            "SELECT body, delivered, uid, mine FROM messages WHERE peer = ? AND tid = ? ORDER BY id DESC LIMIT ?",
            (self._peer(account), int(tid), int(limit)),
        ).fetchall()
        out = []
        for body, delivered, uid, mine in reversed(rows):
            try:
                record = json.loads(body)
            except ValueError:
                continue
            if isinstance(record, dict):
                out.append(record)
                if delivered and mine and uid is not None and record.get("kind") == "msg":
                    out.append({"kind": "dlv", "uid": uid})
        return out

    def last(self, account: str, tid: int) -> dict | None:
        row = self.db.execute(
            "SELECT body FROM messages WHERE peer = ? AND tid = ? AND kind IN ('msg', 'file') ORDER BY id DESC LIMIT 1",
            (self._peer(account), int(tid)),
        ).fetchone()
        if not row:
            return None
        try:
            record = json.loads(row[0])
        except ValueError:
            return None
        return record if isinstance(record, dict) else None

    def clear(self, account: str, tid: int) -> None:
        peer = self._peer(account)
        self.db.execute("DELETE FROM messages WHERE peer = ? AND tid = ?", (peer, int(tid)))
        self.db.execute("DELETE FROM outbox WHERE peer = ? AND tid = ?", (peer, int(tid)))
        self.db.commit()

    def enqueue(self, account: str, tid: int, uid: int, text: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO outbox (uid, peer, tid, body) VALUES (?, ?, ?, ?)",
            (int(uid), self._peer(account), int(tid), text),
        )
        self.db.commit()

    def pending(self) -> list[dict]:
        return [
            {"uid": uid, "peer": peer, "tid": tid, "text": body}
            for uid, peer, tid, body in self.db.execute("SELECT uid, peer, tid, body FROM outbox ORDER BY uid")
        ]

    def drop_out(self, uid: int) -> None:
        self.db.execute("DELETE FROM outbox WHERE uid = ?", (int(uid),))
        self.db.commit()
