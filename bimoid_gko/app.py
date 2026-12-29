"""Ядро приложения: окно входа, связь с сервером, окна, уведомления, значок у часов."""

from __future__ import annotations

import hashlib
import math
import os
import queue
import sys
import threading
import time
from pathlib import Path

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QObject, QProcess, Qt, QTimer, QUrl
from PyQt5.QtGui import QCursor, QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from bimoid_gko import __org__, __version__, files, store, theme, updates
from bimoid_gko import protocol as P
from bimoid_gko.chat import ChatWindow
from bimoid_gko.desktop import Desktop
from bimoid_gko.dialogs import AboutDialog, AddContactDialog, InfoDialog, MessageSearch, OwnDialog, SearchDialog, SettingsDialog, TransportDialog, _cfg_int, ask_text
from bimoid_gko.roster import OWN_STATUSES, STATUS_TITLES, RosterWindow
from bimoid_gko.session import Session
from bimoid_gko.ru_qt import install as install_russian
from bimoid_gko.widgets import SiteCredit, ToastManager, app_icon, avatar, clear_avatars, status_dot, tray_icon, use_icon, wordmark

try:
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
except ImportError:
    QLocalServer = QLocalSocket = None

INSTANCE = f"bimoid-gko-{os.getuid()}"


class Person:
    def __init__(self, account, name, group_id=0, item_id=0, tid=-1, privacy=0, auth=False, general=False, temporary=False):
        self.account = account
        self.name = name or account
        self.roster_name = self.name
        self.profile: dict = {}
        self.profile_at = 0.0
        self.group_id = int(group_id)
        self.item_id = int(item_id)
        self.tid = int(tid)
        self.privacy = int(privacy)
        self.auth = bool(auth)
        self.general = bool(general)
        self.temporary = temporary
        self.status = -1
        self.unread = 0
        self.typing = False
        self.typing_until = 0.0
        self.client = ""
        self.desc = ""
        self.avatar_hash: str = ""
        self.auth_reason = None
        self.last_text = ""
        self.last_time = 0
        self.last_mine = False

    def key(self):
        return (self.account.lower(), self.tid)

    def avatar_path(self) -> Path | None:
        if self.avatar_hash:
            p = store.get_avatar_path(self.avatar_hash)
            if p:
                return p
        return store.get_account_avatar_path(self.account)

    def apply_profile(self, info: dict):
        """Псевдоним с сервера, если контакт не переименован вручную."""
        self.profile = dict(info)
        nick = (info.get("nick") or "").strip()
        label = (self.roster_name or "").strip()
        custom = bool(label) and label.casefold() != self.account.casefold()
        if nick and not custom:
            self.name = nick

    def pack(self) -> dict:
        return {
            "account": self.account, "name": self.name, "group_id": self.group_id,
            "item_id": self.item_id, "tid": self.tid, "privacy": self.privacy,
            "auth": self.auth, "general": self.general,
        }


class LoginWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        cfg = app.cfg
        self.setWindowTitle("Bimoid — вход")
        self.setWindowIcon(app_icon())
        self.setFixedWidth(460)
        self.setStyleSheet(f"LoginWindow {{ background: {theme.BG}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 22, 22, 16)
        outer.setSpacing(12)

        card = QFrame()
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(26, 24, 26, 22)
        form.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(wordmark(300))
        logo.setAlignment(Qt.AlignCenter)
        logo.setToolTip(__org__)
        caption = QLabel("Корпоративный мессенджер <b>Bimoid</b>")
        caption.setObjectName("muted")
        caption.setAlignment(Qt.AlignCenter)
        line = QFrame()
        line.setObjectName("brandstripe")
        line.setFixedHeight(3)
        form.addWidget(logo)
        form.addSpacing(2)
        form.addWidget(caption)
        form.addSpacing(8)
        form.addWidget(line)
        form.addSpacing(8)
        self.user = QLineEdit(cfg.get("login", ""))
        self.user.setPlaceholderText("Учётная запись")
        self.password = QLineEdit(cfg.password if cfg.get("remember") else "")
        self.password.setPlaceholderText("Пароль")
        self.password.setEchoMode(QLineEdit.Password)
        eye = self.password.addAction(QIcon(), QLineEdit.TrailingPosition)
        eye.setText("👁")
        eye.setToolTip("Показать пароль")
        eye.triggered.connect(self.toggle_echo)
        self.status = QComboBox()
        saved = int(cfg.get("status", 0))
        for code, name in OWN_STATUSES:
            self.status.addItem(status_dot(code), name, code)
            if code == saved:
                self.status.setCurrentIndex(self.status.count() - 1)

        self.adv_btn = QPushButton("Параметры подключения  ▸")
        self.adv_btn.setObjectName("link")
        self.adv_btn.clicked.connect(self.toggle_adv)
        self.adv = QWidget()
        adv = QVBoxLayout(self.adv)
        adv.setContentsMargins(0, 0, 0, 0)
        adv.setSpacing(8)
        row = QHBoxLayout()
        self.server = QLineEdit(cfg.get("server", ""))
        self.server.setPlaceholderText("Адрес сервера")
        self.port = QLineEdit(str(cfg.get("port", P.PORT)))
        self.port.setPlaceholderText("Порт")
        self.port.setFixedWidth(84)
        row.addWidget(self.server, 1)
        row.addWidget(self.port)
        self.ssl = QCheckBox("Защищённое соединение (порт 7033)")
        self.ssl.setChecked(bool(cfg.get("ssl")))
        self.ssl.toggled.connect(self.on_ssl)
        adv.addLayout(row)
        adv.addWidget(self.ssl)
        self.adv.setVisible(not cfg.get("server"))
        self.adv_btn.setText("Параметры подключения  " + ("▾" if self.adv.isVisible() else "▸"))

        self.remember = QCheckBox("Запомнить пароль")
        self.remember.setChecked(bool(cfg.get("remember", True)))
        self.autologin = QCheckBox("Входить автоматически")
        self.autologin.setChecked(bool(cfg.get("autologin", False)))
        self.autostart = QCheckBox("Запускать при входе в систему")
        self.autostart.setChecked(store.autostart_enabled())
        self.autostart.toggled.connect(store.set_autostart)
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        self.error.hide()
        self.progress = QLabel("")
        self.progress.setObjectName("muted")
        self.progress.setAlignment(Qt.AlignCenter)
        self.progress.hide()
        self.button = QPushButton("Войти")
        self.button.setObjectName("primary")
        self.button.setMinimumHeight(42)
        self.button.clicked.connect(self.submit)
        for edit in (self.user, self.password, self.server, self.port):
            edit.returnPressed.connect(self.submit)

        form.addWidget(self.user)
        form.addWidget(self.password)
        form.addWidget(self.status)
        form.addWidget(self.adv_btn, 0, Qt.AlignLeft)
        form.addWidget(self.adv)
        form.addWidget(self.remember)
        form.addWidget(self.autologin)
        form.addWidget(self.autostart)
        form.addWidget(self.error)
        form.addSpacing(4)
        form.addWidget(self.button)
        form.addWidget(self.progress)
        outer.addWidget(card)
        self.credit = SiteCredit()
        outer.addWidget(self.credit)
        self.inputs = (self.user, self.password, self.status, self.server, self.port, self.ssl, self.remember, self.autologin)

    def toggle_echo(self):
        hidden = self.password.echoMode() == QLineEdit.Password
        self.password.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)

    def toggle_adv(self):
        self.adv.setVisible(not self.adv.isVisible())
        self.adv_btn.setText("Параметры подключения  " + ("▾" if self.adv.isVisible() else "▸"))
        self.adjustSize()

    def on_ssl(self, checked: bool):
        current = self.port.text().strip()
        if checked and current in ("", "7023"):
            self.port.setText("7033")
        elif not checked and current == "7033":
            self.port.setText("7023")

    def show_error(self, text: str):
        self.set_busy(None)
        self.error.setText(text)
        self.error.setVisible(bool(text))
        self.adjustSize()

    def set_busy(self, text):
        busy = text is not None
        for w in self.inputs:
            w.setEnabled(not busy)
        self.button.setText("Отмена" if busy else "Войти")
        self.progress.setText(text or "")
        self.progress.setVisible(busy)
        if busy:
            self.error.hide()

    def submit(self):
        if self.progress.isVisible():
            self.app.cancel_login()
            return
        server = self.server.text().strip()
        login = self.user.text().strip()
        password = self.password.text()
        try:
            port = int(self.port.text().strip() or P.PORT)
        except ValueError:
            port = 0
        if not login or not password:
            self.show_error("Введите учётную запись и пароль")
            return
        if not server:
            self.adv.show()
            self.show_error("Укажите адрес сервера в параметрах подключения")
            self.server.setFocus()
            return
        if not 1 <= port <= 65535:
            self.adv.show()
            self.show_error("Порт должен быть числом от 1 до 65535")
            return
        cfg = self.app.cfg
        cfg["server"] = server
        cfg["port"] = port
        cfg["ssl"] = self.ssl.isChecked()
        cfg["login"] = login
        cfg["remember"] = self.remember.isChecked()
        cfg["autologin"] = self.autologin.isChecked() and self.remember.isChecked()
        cfg["status"] = int(self.status.currentData())
        cfg.password = password if self.remember.isChecked() else ""
        cfg.save()
        self.app.start_session(server, port, login, password, int(self.status.currentData()), self.ssl.isChecked())

    def closeEvent(self, event):
        if self.app.state in ("offline",) and not self.app.quitting:
            event.accept()
            self.app.quit()
            return
        event.accept()


class App(QObject):
    def __init__(self, qapp: QApplication, autostart: bool):
        super().__init__()
        self.qapp = qapp
        self.cfg = store.Config()
        self.volatile = {}
        self.waiting = {}
        self.verified = set()
        self.presence_after = float("inf")
        use_icon(self.cfg.get("app_icon") or "bubble")
        self.autostart = autostart
        self.session: Session | None = None
        self.state = "offline"
        self.login = ""
        self.password = ""
        self.nick = ""
        self.my_status = int(self.cfg.get("status", 0))
        self.people: dict = {}
        self.groups: dict = {}
        self.history = store.History("account")
        self.sent: dict = {}
        self.avatar_pending: set[str] = set()
        self.own_avatar_hash: str = ""
        self.files: dict = {}
        self.transports: dict = {}
        self.tp_catalog: list = []
        self.own_info: dict = {}
        self.own_dialog = None
        self.file_events: queue.Queue = queue.Queue()
        self.update_events: queue.Queue = queue.Queue()
        self._update_busy = False
        self._file_order = 0
        self.pending_info = None
        self.quitting = False
        self.leaving = False
        self.reveal_on_ready = True
        self.search_dialog = None
        self.last_sound = 0.0
        self.was_online = False
        self.toasts = ToastManager(self.open_from_toast)
        self.joined = self.cfg.get("layout", "joined") != "split"
        self.login_win = LoginWindow(self)
        self.roster = RosterWindow(self)
        self.chat = ChatWindow(self)
        self.apply_layout()
        self.apply_window_options()
        self.tray = None
        self.tray_icons = (tray_icon(False), tray_icon(True))
        self.tray_green = False
        self.tray_blink = QTimer(self)
        self.tray_blink.setInterval(800)
        self.tray_blink.timeout.connect(self._blink_tray)
        self._build_tray()
        self.desktop = Desktop(self)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.pump)
        self.poll.start(50)
        self.profile_timer = QTimer(self)
        self.profile_timer.timeout.connect(self.refresh_profiles)
        self.profile_timer.start(20000)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.expire_typing)
        self.tick.start(1000)
        self.housekeeping = QTimer(self)
        self.housekeeping.timeout.connect(self.maintain_downloads)
        self.housekeeping.start(6 * 60 * 60 * 1000)
        QTimer.singleShot(0, self.boot)

    # ---------- запуск и вход

    def boot(self):
        store.ensure_desktop_shortcut()
        cfg = self.cfg
        password = cfg.password
        ready = bool(cfg.get("server") and cfg.get("login") and password and cfg.get("autologin"))
        if ready:
            hidden = self.autostart and bool(cfg.get("start_hidden", True)) and self.tray_available()
            self.reveal_on_ready = not hidden
            if not hidden:
                self.present(self.login_win)
            self.start_session(cfg["server"], int(cfg.get("port", P.PORT)), cfg["login"], password, int(cfg.get("status", 0)), bool(cfg.get("ssl")))
        else:
            self.reveal_on_ready = True
            self.present(self.login_win)
            (self.login_win.user if not self.login_win.user.text() else self.login_win.password).setFocus()
        QTimer.singleShot(1500, self.maintain_downloads)
        if cfg.get("check_updates", True):
            QTimer.singleShot(6000, lambda: self.check_updates(False))

    def start_session(self, server, port, login, password, status, use_ssl):
        if self.login and login.lower() != self.login.lower():
            self.toasts.close_for(None)
            self.volatile.clear()
            self.own_info.clear()
            self.own_avatar_hash = ""
            self._cancel_files()
        self.stop_session()
        if self.login and login.lower() != self.login.lower():
            self.people.clear()
            self.groups.clear()
            self.sent.clear()
            self.close_all_chats()
        self.login = login
        self.password = password
        self.nick = ""
        self.desktop.auto = None
        self.my_status = status
        self.waiting.clear()
        self.verified.clear()
        self.history = store.History(login)
        self.leaving = False
        self.was_online = False
        self.state = "connecting"
        self.login_win.set_busy("Подключение…")
        self.session = Session(server, port, login, password, status, use_ssl, self.cfg.get("status_desc", "") or "")
        self.session.auto_reconnect = self.cfg.get("reconnect", True)
        self.session.start()
        self.refresh_chrome()

    def stop_session(self):
        if self.session is not None:
            self.session.stop()
            self.session = None

    def cancel_login(self):
        self.leaving = True
        self.stop_session()
        self.state = "offline"
        self.login_win.set_busy(None)
        self.refresh_chrome()

    def reconnect(self):
        cfg = self.cfg
        password = self.password or cfg.password
        if not (cfg.get("server") and self.login and password):
            self.show_login()
            return
        was_online = self.was_online
        self.start_session(cfg["server"], int(cfg.get("port", P.PORT)), self.login, password, self.my_status, bool(cfg.get("ssl")))
        self.was_online = was_online
        self.roster.set_banner("Подключение…", False)

    def show_login(self):
        self.roster.hide()
        self.login_win.set_busy(None)
        self.present(self.login_win)

    def logout(self):
        self.volatile.clear()
        self.waiting.clear()
        self.verified.clear()
        self.leaving = True
        self._cancel_files()
        self.stop_session()
        self.state = "offline"
        self.was_online = False
        self.people.clear()
        self.groups.clear()
        self.sent.clear()
        self.close_all_chats()
        self.toasts.close_for(None)
        self.roster.rebuild()
        self.roster.set_banner("", False)
        self.cfg["autologin"] = False
        self.cfg.save()
        self.login_win.autologin.setChecked(False)
        self.show_login()
        self.refresh_chrome()

    def close_all_chats(self):
        for idx in reversed(range(self.chat.tabs.count())):
            self.chat.close_index(idx)
        self.chat.hide()

    def quit(self):
        self.quitting = True
        self.leaving = True
        self.save_geometry()
        self._cancel_files()
        self.stop_session()
        if self.tray:
            self.tray.hide()
        for toast in list(self.toasts.toasts):
            toast.close()
        self.qapp.quit()

    def save_geometry(self):
        self.cfg["roster_geometry"] = bytes(self.roster.saveGeometry().toBase64().data()).decode("ascii")
        self.cfg["chat_geometry"] = bytes(self.chat.saveGeometry().toBase64().data()).decode("ascii")
        self.cfg.save()

    # ---------- события сессии

    def pump(self):
        session = self.session
        if session is not None:
            self._drain(session.events, session)
        self._drain(self.file_events, None)
        self._drain(self.update_events, None)

    def _drain(self, source, session):
        for _ in range(200):
            try:
                event = source.get_nowait()
            except queue.Empty:
                return
            if session is not None and session is not self.session:
                return
            try:
                self.on_event(event)
            except Exception as exc:
                print("bimoid-gko:", event[0], exc, file=sys.stderr)

    def on_event(self, event: tuple):
        kind = event[0]
        handler = getattr(self, "ev_" + kind, None)
        if handler is not None:
            handler(*event[1:])

    def ev_status(self, text):
        if self.state == "connecting":
            self.login_win.set_busy(text)

    def ev_log(self, text):
        print("bimoid-gko:", text, file=sys.stderr)

    def ev_reconnecting(self, attempt, delay):
        self.state = "reconnecting"
        self.mark_all_offline()
        self.roster.set_banner(f"Нет связи с сервером. Повтор через {delay} с.", True)
        self.refresh_chrome()

    def ev_auth_fail(self, text):
        if self.was_online:
            self.state = "offline"
            self.mark_all_offline()
            self.roster.set_banner(text, True)
            self.refresh_chrome()
            if not self.roster.isVisible() and self.tray:
                self.tray.showMessage("Bimoid", text, QSystemTrayIcon.Warning, 6000)
            return
        self.state = "offline"
        self.stop_session()
        self.login_win.show_error(text)
        self.show_login()
        self.refresh_chrome()

    def ev_lost(self, text):
        if self.leaving or self.state == "offline":
            return
        self.state = "offline"
        self.mark_all_offline()
        self.roster.set_banner(text, True)
        self.refresh_chrome()

    def ev_ready(self):
        self.presence_after = time.monotonic() + 8
        first = not self.was_online
        self.state = "online"
        self.was_online = True
        self.login_win.set_busy(None)
        self.login_win.hide()
        self.roster.set_banner("", False)
        if first and self.reveal_on_ready:
            self.show_roster()
        elif first and self.tray:
            self.tray.showMessage("Bimoid", "Вы в сети. Bimoid работает в фоне.", QSystemTrayIcon.Information, 3000)
        self.reveal_on_ready = True
        self.flush_outbox()
        self.refresh_chrome()

    def ev_dropped(self, text):
        self.state = "reconnecting"
        self.mark_all_offline()
        self.roster.set_banner(text + " Соединение восстанавливается.", True)
        self.refresh_chrome()

    def ev_roster(self, contacts, groups):
        self.groups = {int(g["item_id"]): g["name"] for g in groups}
        old = self.people
        fresh = {}
        for raw in contacts:
            person = Person(raw["account"], raw["name"], raw["group_id"], raw["item_id"], raw.get("tid", -1),
                            raw.get("privacy", 0), raw.get("auth"), raw.get("general"))
            prev = old.get(person.key())
            if prev is not None:
                for attr in ("unread", "auth_reason", "last_text", "last_time", "last_mine"):
                    setattr(person, attr, getattr(prev, attr))
                if getattr(prev, "profile", None):
                    person.profile_at = getattr(prev, "profile_at", 0)
                    person.apply_profile(prev.profile)
            else:
                self._load_last(person)
            fresh[person.key()] = person
        for key, prev in old.items():
            if key not in fresh and (prev.temporary or prev.unread or key in self.chat.pages):
                prev.temporary = True
                prev.status = -1
                fresh[key] = prev
        self.people = fresh
        self.roster.schedule()
        self.chat.refresh_all()
        QTimer.singleShot(400, self.refresh_profiles)

    def _load_last(self, person):
        row = self.history.last(person.account, person.tid)
        if row:
            if row.get("kind") == "file":
                person.last_text = "Файл: " + (row.get("title") or "")
            else:
                person.last_text = row.get("text", "")
            person.last_time = int(row.get("t", 0))
            person.last_mine = bool(row.get("mine"))

    def ev_presence(self, account, tid, status, client, desc, avatar_hash=""):
        if (account or "").lower() == (self.login or "").lower():
            if avatar_hash:
                self.own_avatar_hash = avatar_hash.lower()
                store.set_account_avatar_hash(self.login, self.own_avatar_hash)
                self._ensure_avatar(self.own_avatar_hash)
                self.roster.refresh_profile()
            return
        person = self.people.get((account.lower(), int(tid)))
        if person is None:
            return
        entered = person.status < 0 and int(status) >= 0
        person.status = int(status)
        if entered and time.monotonic() > self.presence_after:
            self.contact_event(person, "online", "В сети")
        person.client = client or ""
        person.desc = desc or ""
        if avatar_hash:
            person.avatar_hash = avatar_hash.lower()
            store.set_account_avatar_hash(person.account, person.avatar_hash)
            self._ensure_avatar(person.avatar_hash, person.tid)
        self.person_changed(person.key(), resort=True)
        if int(status) >= 0 and time.time() - person.profile_at > 15:
            self.refresh_profiles(person)

    def _ensure_avatar(self, avatar_hash: str, tid: int = -1) -> None:
        avatar_hash = (avatar_hash or "").strip().lower()
        if len(avatar_hash) != 32 or store.get_avatar_path(avatar_hash):
            return
        if avatar_hash in self.avatar_pending:
            return
        if self.session is None or self.state != "online":
            return
        try:
            h_bin = bytes.fromhex(avatar_hash)
        except ValueError:
            return
        if len(h_bin) != 16:
            return
        try:
            tid_i = -1 if tid is None else int(tid)
        except (TypeError, ValueError):
            tid_i = -1
        self.avatar_pending.add(avatar_hash)
        self.session.request_avatar(h_bin, tid_i)

    def ev_avatar_fail(self, avatar_hash: str = ""):
        if avatar_hash:
            self.avatar_pending.discard(avatar_hash.lower())
        else:
            self.avatar_pending.clear()

    def ev_avatar_data(self, avatar_hash: str, data: bytes, _tid: int):
        avatar_hash = (avatar_hash or "").lower()
        self.avatar_pending.discard(avatar_hash)
        if data and avatar_hash:
            store.save_avatar(avatar_hash, data)
            clear_avatars()
            self.roster.schedule()
            self.chat.refresh_all()
            self.roster.refresh_profile()

    def _refresh_own_photo(self):
        clear_avatars()
        self.roster.schedule()
        self.chat.refresh_all()
        self.roster.refresh_profile()
        dlg = self.own_dialog
        if dlg is not None and dlg.isVisible():
            dlg.refresh_avatar_preview()

    def ev_avatar_saved(self, code: int):
        job = getattr(self, "_avatar_job", "")
        self._avatar_job = ""
        if code == 0:
            self.flash("Аватарка удалена" if job == "del" else "Аватарка сохранена")
            self._refresh_own_photo()
            return
        backup = getattr(self, "_avatar_backup", "")
        self.own_avatar_hash = backup
        if self.login:
            store.set_account_avatar_hash(self.login, backup)
        self._refresh_own_photo()
        if code == 4:
            self.flash("Аватарка больше, чем принимает сервер")
        elif code == 5:
            self.flash("Аватарка слишком маленькая")
        else:
            self.flash(f"Не удалось сохранить аватарку (код {code})")

    def own_avatar_path(self) -> Path | None:
        if self.own_avatar_hash:
            p = store.get_avatar_path(self.own_avatar_hash)
            if p:
                return p
        return store.get_account_avatar_path(self.login)

    def _encode_avatar(self, data: bytes) -> bytes | None:
        from PyQt5.QtGui import QImage
        img = QImage.fromData(data)
        if img.isNull():
            return None
        side = 128
        while side >= 48:
            scaled = img
            if img.width() > side or img.height() > side:
                scaled = img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            if not scaled.save(buf, "PNG"):
                return None
            raw = bytes(ba)
            if 64 <= len(raw) <= 32768:
                return raw
            if len(raw) < 64:
                return None
            side = int(side * 3 / 4)
        return None

    def set_own_avatar(self, data: bytes) -> bool:
        if self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return False
        png_bytes = self._encode_avatar(data)
        if not png_bytes:
            self.flash("Это изображение сервер не примет")
            return False
        h = hashlib.md5(png_bytes).hexdigest()
        self._avatar_backup = self.own_avatar_hash
        self._avatar_job = "set"
        store.save_avatar(h, png_bytes)
        store.set_account_avatar_hash(self.login, h)
        self.own_avatar_hash = h
        self.session.set_avatar(png_bytes)
        self._refresh_own_photo()
        return True

    def delete_own_avatar(self) -> bool:
        if self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return False
        self._avatar_backup = self.own_avatar_hash
        self._avatar_job = "del"
        self.session.delete_avatar()
        self.own_avatar_hash = ""
        store.set_account_avatar_hash(self.login, "")
        self._refresh_own_photo()
        return True

    def ev_offline(self, account, tid):
        person = self.person_by(account, tid)
        if person is None:
            return
        if person.status >= 0 and time.monotonic() > self.presence_after:
            self.contact_event(person, "offline", "Вышел из сети")
        person.status = -1
        person.typing = False
        self.toasts.close_for(person.key(), typing_only=True)
        self.person_changed(person.key(), resort=True)

    def save_messages(self, person):
        return self.cfg.get("history_other" if person.temporary else "history_known", True)

    def record_message(self, person, record):
        if self.save_messages(person):
            return self.history.append(person.account, person.tid, record)
        # Без записи на диск сообщение должно остаться доступным до открытия чата.
        rows = self.volatile.setdefault(person.key(), [])
        if record["uid"] and any(row["uid"] == record["uid"] and row["mine"] == record["mine"] for row in rows):
            return False
        rows.append(record)
        del rows[:-1000]
        return True

    def filter_message(self, account, tid, text, uid, when, offline, report):
        key = (account.lower(), int(tid))
        known = self.people.get(key)
        if known and not known.temporary:
            return False
        if self.cfg.get("contacts_only"):
            if self.cfg.get("blocked_notice", True) and self.tray:
                self.tray.showMessage("Bimoid", f"Заблокировано сообщение от {account}")
            return True
        if not self.cfg.get("challenge") or key in self.verified:
            return False
        if self.cfg.get("transport_only") and int(tid) < 0:
            return False
        answers = {s.strip().casefold() for s in self.cfg.get("answers", "").split(",") if s.strip()}
        question = self.cfg.get("question", "").strip()
        if not answers or not question:
            return True
        if key in self.waiting and text.strip().casefold() in answers:
            self.verified.add(key)
            for msg in self.waiting.pop(key):
                self.ev_message(*msg)
            return True
        if key not in self.waiting:
            if len(self.waiting) >= 100:
                return True
            self.waiting[key] = []
            if self.session and self.state == "online":
                self.session.send_message(account, question, tid)
        queue = self.waiting[key]
        if len(queue) < 10:
            queue.append((account, tid, text, uid, when, offline, report))
        return True

    def ev_message(self, account, tid, text, uid, when, offline=False, report=False):
        if self.filter_message(account, tid, text, uid, when, offline, report):
            return
        person = self.ensure(account, tid)
        record = {"kind": "msg", "mine": False, "text": text, "t": int(when), "uid": int(uid)}
        if offline:
            record["offline"] = True
        if not self.record_message(person, record):
            return
        if report:
            self.note_read_receipt(person, int(uid))
        person.typing = False
        self.toasts.close_for(person.key(), typing_only=True)
        person.last_text = text
        person.last_time = int(when)
        person.last_mine = False
        page = self.chat.page(person.key(), create=False)
        if page is not None:
            page.add(record)
        if self.chat.is_reading(person.key()):
            if not self.cfg.get("inactive_only") and self.allow_popup(person):
                self.show_popup(person, text, persistent=False)
            if self.cfg.get("sound_active"):
                self.play_sound()
            self.person_changed(person.key(), resort=True)
            return
        person.unread += 1
        self.person_changed(person.key(), resort=True)
        self.notify(person, text, message=True)
        if self.cfg.get("raise_chat") and not offline:
            self.open_chat(person.key())

    def ev_delivered(self, uid):
        uid = int(uid)
        key = self.sent.pop(uid, None)
        person = self.people.get(key) if key is not None else None
        if person is not None and self.history is not None:
            self.history.append(person.account, person.tid, {"kind": "dlv", "uid": uid})
        elif self.history is not None:
            found = self.history.mark_delivered(uid)
            if found is not None:
                person = self.person_by(found[0], found[1])
                if person is not None:
                    key = person.key()
        if key is None:
            return
        page = self.chat.page(key, create=False)
        if page is not None:
            page.delivered(uid)

    def person_by(self, account: str, tid: int):
        account = (account or "").lower()
        if not account:
            return None
        person = self.people.get((account, int(tid)))
        if person is not None:
            return person
        if int(tid) in (0, -1):
            person = self.people.get((account, -1 if int(tid) == 0 else 0))
            if person is not None:
                return person
        found = [p for p in self.people.values() if p.account.lower() == account]
        return found[0] if len(found) == 1 else None

    def ev_typing(self, account, tid, active):
        person = self.person_by(account, tid)
        if person is None:
            return
        if not active:
            self.toasts.close_for(person.key(), typing_only=True)
        elif (not person.typing and self.cfg.get("popup_typing", True)
              and self.allow_popup(person) and person.privacy != 3):
            self.toasts.show(person.key(), person.name, "Печатает сообщение…",
                             avatar(person.name, person.account, 40, person.status, person.avatar_path()),
                             typing=True)
        person.typing = bool(active)
        person.typing_until = time.time() + 12
        self.person_changed(person.key())

    def ev_auth_req(self, account, tid, reason, _code):
        person = self.ensure(account, tid)
        person.auth_reason = reason or "Пользователь просит добавить его в контакты."
        self.system_line(person, "Запрос авторизации: " + person.auth_reason)
        if not self.chat.is_reading(person.key()):
            person.unread += 1
            self.notify(person, "Запрос авторизации")
        self.person_changed(person.key(), resort=True)

    def ev_auth_reply(self, account, tid, _extra, code):
        person = self.ensure(account, tid)
        self.system_line(person, "Контакт разрешил авторизацию" if code == 1 else "Контакт отклонил авторизацию")

    def ev_auth_revoke(self, account, tid, reason, _code):
        person = self.ensure(account, tid)
        self.system_line(person, "Контакт отозвал авторизацию" + (f": {reason}" if reason else ""))

    def refresh_profiles(self, only=None):
        if self.session is None or self.state != "online":
            return
        people = [only] if only is not None else list(self.people.values())
        now = time.time()
        for person in people:
            if person is None or person.temporary or person.tid >= 0 or not person.account:
                continue
            if only is None and now - person.profile_at < 15:
                continue
            person.profile_at = now
            self.session.request_details(person.account, person.tid)

    def ev_details(self, info):
        account = (info.get("account") or "").strip()
        for person in list(self.people.values()):
            if person.tid >= 0 or person.account.casefold() != account.casefold():
                continue
            person.profile_at = time.time()
            person.apply_profile(info)
            self.person_changed(person.key(), resort=True)
        key = self.pending_info
        if not key:
            return
        person = self.people.get(key)
        if person is None or (account and person.account.casefold() != account.casefold()):
            return
        self.pending_info = None
        parent = self.chat if self.chat.isActiveWindow() else self.roster
        InfoDialog(parent, person, info).exec_()

    def ev_details_fail(self, account, text):
        key = self.pending_info
        if not key:
            return
        person = self.people.get(key)
        if person is not None and account and person.account.casefold() != account.casefold():
            return
        self.pending_info = None
        self.flash(text)

    def ev_nick(self, nick):
        self.nick = nick
        self.refresh_chrome()

    def ev_own_details(self, info):
        self.own_info = dict(info)
        if self.own_dialog is not None and self.own_dialog.isVisible():
            self.own_dialog.fill(info)

    def ev_details_saved(self, code):
        if self.own_dialog is not None and self.own_dialog.isVisible():
            self.own_dialog.status.setText("Сохранено на сервере" if code == 0 else "Сервер не принял данные")
        self.flash("Данные сохранены" if code == 0 else "Сервер не принял данные")

    def ev_transports(self, items):
        self.transports = {int(item["item_id"]): dict(item) for item in items}
        self._merge_catalog()

    def ev_tp_catalog(self, limit, catalog):
        self.tp_catalog = list(catalog)
        self.tp_limit = limit
        self._merge_catalog()

    def ev_tp_ready(self, tid, blob):
        item = self.transports.get(int(tid))
        if item is not None:
            item["settings"] = bytes(blob or b"")

    def ev_tp_saved(self, tid, code):
        if code == 0 and self.session is not None:
            self.session.transport_online(int(tid))
            self.flash("Транспорт подключается")
        else:
            self.flash("Сервер не принял настройки транспорта")

    def ev_tp_info(self, tid, code):
        names = {
            0: "в сети", 1: "не в сети", 2: "статус изменён", 3: "не удалось подключиться",
            4: "учётная запись неверна", 5: "временно недоступен", 6: "неверный пароль",
            7: "неверный вход", 8: "вход с другого места", 9: "попробуйте позже",
        }
        item = self.transports.get(int(tid)) or {}
        title = item.get("name") or "Транспорт"
        self.flash(f"{title}: {names.get(int(code), 'состояние ' + str(code))}")

    def _merge_catalog(self):
        by_uuid = {row.get("uuid"): row for row in self.tp_catalog}
        for item in self.transports.values():
            spec = by_uuid.get(item.get("uuid"))
            if not spec:
                continue
            item["host"] = item.get("host") or spec.get("host") or ""
            item["port"] = item.get("port") or spec.get("port") or 0
            if spec.get("name"):
                item["name"] = item.get("name") or spec["name"]

    def ev_search_row(self, row):
        if self.search_dialog:
            self.search_dialog.add_row(row)

    def ev_search_end(self, message):
        if self.search_dialog:
            self.search_dialog.finish(message)

    def ev_error(self, text):
        parent = self.chat if self.chat.isActiveWindow() else self.roster
        QMessageBox.warning(parent, "Bimoid", text)

    def ev_op_ok(self, op, new_id):
        if not op:
            return
        kind = op[0]
        if kind == "add_contact" and new_id:
            _k, account, name, group_id, tid = op
            key = (account.lower(), int(tid))
            person = self.people.get(key) or Person(account, name, group_id, new_id, tid)
            person.name = name
            person.group_id = int(group_id)
            person.item_id = int(new_id)
            person.temporary = False
            if key not in self.people:
                self._load_last(person)
            self.people[key] = person
            self.person_changed(key, resort=True)
        elif kind == "add_group" and new_id:
            self.groups[int(new_id)] = op[1]
        elif kind == "mod_group":
            self.groups[int(op[1])] = op[2]
        elif kind == "patch":
            data = op[1]
            person = self.by_item(data["item_id"])
            if person is not None:
                person.name = data["name"]
                person.group_id = int(data["group_id"])
                person.privacy = int(data["privacy"])
                self.person_changed(person.key(), resort=True)
        elif kind == "del":
            self.remove_item(op[1])
        self.roster.schedule()

    def ev_item(self, info):
        if info.get("type") == P.OBIMP_GROUP:
            if info.get("op") == 2:
                self.groups.pop(int(info["item_id"]), None)
            else:
                self.groups[int(info["item_id"])] = info.get("name") or "Группа"
        elif info.get("type") == P.OBIMP_CONTACT:
            if info.get("op") == 2:
                self.remove_item(info["item_id"])
            elif info.get("account"):
                person = Person(info["account"], info.get("name"), info.get("group_id") or 0, info["item_id"],
                                info.get("tid", -1), info.get("privacy") or 0, info.get("auth"), info.get("general"))
                prev = self.people.get(person.key())
                if prev is not None:
                    for attr in ("unread", "status", "auth_reason", "last_text", "last_time", "last_mine", "client", "desc"):
                        setattr(person, attr, getattr(prev, attr))
                    if getattr(prev, "profile", None):
                        person.profile_at = getattr(prev, "profile_at", 0)
                        person.apply_profile(prev.profile)
                else:
                    self._load_last(person)
                self.people[person.key()] = person
        self.roster.schedule()
        self.chat.refresh_all()

    def ev_ft_params(self, _enabled, _host, _port):
        return

    def ev_file_offer(self, account, tid, unique, count, size, name, host, port, proxy_host, proxy_port):
        person = self.ensure(account, tid)
        title = name if count <= 1 else f"{name} и ещё {count - 1}"
        self._file_order += 1
        job = {
            "id": unique.hex(),
            "key": person.key(),
            "title": title,
            "detail": "Нажмите, чтобы принять",
            "phase": "offer",
            "ratio": 0,
            "paths": [],
            "thread": None,
            "order": self._file_order,
            "incoming": True,
            "size": size,
            "t": int(time.time()),
            "offer": {
                "account": account, "unique": unique, "count": count, "size": size,
                "name": name, "host": host, "port": port,
                "proxy_host": proxy_host, "proxy_port": proxy_port,
            },
        }
        self.files[unique.hex()] = job
        self.open_chat(person.key())
        self._remember_file(job)
        self.flash(f"Файл «{title}» — нажмите на него в переписке, чтобы принять")
        if not self.chat.is_reading(person.key()):
            person.unread += 1
            self.notify(person, f"Файл: {title}")
        self.person_changed(person.key(), resort=True)
        self._touch(person.key())

    def ev_file_reply(self, unique, code, host, port):
        job = self.files.get(unique.hex())
        thread = job.get("thread") if job else None
        if thread is not None:
            thread.push(("reply", code, host, port))

    def ev_file_control(self, unique, code):
        job = self.files.get(unique.hex())
        thread = job.get("thread") if job else None
        if thread is not None:
            thread.push(("ctrl", code))

    def ev_file_state(self, fid, phase, detail):
        job = self.files.get(fid)
        if job is None or job["phase"] in ("done", "error", "closed"):
            return
        job["phase"] = phase
        job["detail"] = detail
        self._remember_file(job)

    def ev_file_progress(self, fid, got, total):
        job = self.files.get(fid)
        if job is None or job["phase"] in ("done", "error", "closed"):
            return
        job["phase"] = "progress"
        job["ratio"] = 0 if not total else int(got * 100 / total)
        job["detail"] = f"{files.human_size(got)} из {files.human_size(total or got)}"
        self._remember_file(job)

    def ev_file_done(self, fid, paths):
        job = self.files.get(fid)
        if job is None:
            return
        job["phase"] = "done"
        job["ratio"] = 100
        job["paths"] = list(paths)
        names = ", ".join(Path(path).name for path in paths) or job["title"]
        job["detail"] = paths[0] if len(paths) == 1 else (str(Path(paths[0]).parent) if paths else ("Получен" if job["incoming"] else "Отправлен"))
        self._remember_file(job)
        person = self.people.get(job["key"])
        if person is not None and job["incoming"] and not self.chat.is_reading(person.key()):
            self.notify(person, f"Файл получен: {names}")
        if job["incoming"]:
            QTimer.singleShot(0, self.maintain_downloads)

    def ev_file_fail(self, fid, text):
        job = self.files.get(fid)
        if job is None or job["phase"] == "closed":
            return
        job["phase"] = "error"
        job["detail"] = text
        self._remember_file(job)

    # ---------- модель

    def ensure(self, account: str, tid: int) -> Person:
        key = (account.lower(), int(tid))
        person = self.people.get(key)
        if person is None:
            person = Person(account, account, 0, 0, int(tid), temporary=True)
            self._load_last(person)
            self.people[key] = person
            self.roster.schedule()
        return person

    def by_item(self, item_id: int):
        for person in self.people.values():
            if person.item_id == int(item_id) and not person.temporary:
                return person
        return None

    def remove_item(self, item_id: int):
        for key, person in list(self.people.items()):
            if person.item_id == int(item_id) and not person.temporary:
                if key in self.chat.pages:
                    person.temporary = True
                    person.item_id = 0
                else:
                    del self.people[key]
        self.groups.pop(int(item_id), None)
        self.roster.schedule()

    def mark_all_offline(self):
        self.toasts.close_for(None, typing_only=True)
        for person in self.people.values():
            person.status = -1
            person.typing = False
        self.roster.schedule()
        self.chat.refresh_all()

    def expire_typing(self):
        now = time.time()
        for person in self.people.values():
            if person.typing and now > person.typing_until:
                person.typing = False
                self.toasts.close_for(person.key(), typing_only=True)
                self.person_changed(person.key())

    def person_changed(self, key, resort: bool = False):
        if resort:
            self.roster.schedule()
        else:
            self.roster.repaint_person(key)
        self.chat.update_tab(key)
        self.refresh_tray()

    def status_text(self, person) -> str:
        if person.privacy == 3:
            return "в игноре"
        if person.temporary and person.status < 0:
            return "не в списке контактов"
        base = P.STATUS_NAMES.get(person.status, "не в сети")
        return f"{base} · {person.desc}" if person.desc else base

    def unread_total(self) -> int:
        return sum(p.unread for p in self.people.values())

    def system_line(self, person, text: str):
        record = {"kind": "sys", "text": text, "t": int(time.time())}
        if self.cfg.get("history_service", False):
            self.history.append(person.account, person.tid, record)
        self.play_sound("service")
        page = self.chat.page(person.key(), create=False)
        if page is not None:
            page.add(record)

    # ---------- действия пользователя

    def session_call(self, name: str, *args):
        if self.session is not None and self.state == "online":
            getattr(self.session, name)(*args)
            return True
        self.flash("Нет связи с сервером")
        return False

    def flash(self, text: str):
        QToolTip.showText(QCursor.pos(), text)

    def show_roster(self):
        self.login_win.hide()
        self.present(self.roster)

    def present(self, window):
        if window is self.roster and not self.joined:
            self.roster.fit_column()
        elif window is self.chat and not self.joined:
            self.chat.fit_beside(self.roster)
        if window.isMinimized():
            window.showNormal()
        window.setWindowOpacity(_cfg_int(self.cfg, "opacity", 100) / 100 if window is self.roster else 1.0)
        window.show()
        window.raise_()
        window.activateWindow()

    def reveal(self):
        if self.state in ("online", "reconnecting") or self.was_online:
            self.show_roster()
        else:
            self.show_login()

    def open_chat(self, key, focus: bool = True):
        if key not in self.people:
            return
        self.chat.open(key, focus)
        self.mark_read(key)

    def open_from_toast(self, key):
        self.open_chat(key)

    def mark_read(self, key, *, keep_popups=False):
        person = self.people.get(key)
        if person is None:
            return
        if not keep_popups:
            self.toasts.close_for(key)
        self.flush_receipts(person)
        if person.unread:
            person.unread = 0
            self.person_changed(key)

    def note_read_receipt(self, person, uid: int) -> None:
        self.history.hold_ack(person.account, int(uid))
        if self.chat.is_reading(person.key()):
            self.flush_receipts(person)

    def flush_receipts(self, person) -> None:
        if self.session is None or self.state != "online":
            return
        pending = self.history.pending_acks(person.account)
        sent = [int(uid) for uid in pending if self.session.send_report(person.account, int(uid))]
        if sent:
            self.history.drop_acks(person.account, sent)

    def send_message(self, key, text: str) -> bool:
        person = self.people.get(key)
        if person is None:
            return False
        uid = int(time.time() * 1000) & 0x7FFFFFFF
        while uid in self.sent or (self.history is not None and self.history.uid_taken(uid)):
            uid = (uid + 1) & 0x7FFFFFFF
        handed = self.session.send_message(person.account, text, person.tid, uid) if self.session and self.state == "online" else None
        if handed:
            self.sent[uid] = key
        else:
            self.history.enqueue(person.account, person.tid, uid, text)
            self.flash("Сообщение сохранится и уйдёт, когда появится связь")
        record = {"kind": "msg", "mine": True, "text": text, "t": int(time.time()), "uid": uid}
        self.record_message(person, record)
        if handed:
            self.play_sound("sent")
        person.last_text = text
        person.last_time = record["t"]
        person.last_mine = True
        page = self.chat.page(key, create=False)
        if page is not None:
            page.add(record)
        self.person_changed(key, resort=True)
        return True

    def flush_outbox(self):
        if self.session is None or self.state != "online":
            return
        for item in self.history.pending():
            uid = self.session.send_message(item["peer"], item["text"], item["tid"], item["uid"])
            if uid:
                self.history.drop_out(item["uid"])
                person = self.people.get((item["peer"].lower(), int(item["tid"])))
                if person is not None:
                    self.sent[uid] = person.key()

    def apply_layout(self):
        self.joined = self.cfg.get("layout", "joined") != "split"
        if self.joined:
            self.roster.take_chat(self.chat.tabs)
            self.chat.hide()
            self.chat.set_tabbar(False)
            self.roster.set_joined(True)
        else:
            self.roster.release_chat(self.chat.tabs)
            self.chat.setCentralWidget(self.chat.tabs)
            self.chat.set_tabbar(True)
            self.roster.set_joined(False)
            if self.chat.pages:
                self.present(self.chat)

    def apply_look(self):
        theme.apply(self.qapp, self.cfg.get("theme", "light"), self.cfg.get("font_family") or "", float(self.cfg.get("font_size", 10) or 10))
        use_icon(self.cfg.get("app_icon") or "bubble")
        self.tray_icons = (tray_icon(False), tray_icon(True))
        clear_avatars()
        self.qapp.setWindowIcon(app_icon())
        self.login_win.setStyleSheet(f"LoginWindow {{ background: {theme.BG}; }}")
        self.login_win.credit.refresh()
        self.roster.restyle()
        for page in self.chat.pages.values():
            page.restyle()
        for widget in self.qapp.allWidgets():
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        self.roster.schedule()
        self.chat.refresh_all()
        self.refresh_chrome()

    def send_typing(self, key, active: bool):
        if active and not self.cfg.get("send_typing", True):
            return
        person = self.people.get(key)
        if person is not None and self.session is not None and self.state == "online":
            self.session.send_typing(person.account, 1 if active else 0, person.tid)

    def set_status(self, status: int, desc=None):
        self.desktop.auto = None
        self.my_status = status
        if desc is not None:
            self.cfg["status_desc"] = desc
        self.cfg["status"] = status
        self.cfg.save()
        if self.state == "online" and self.session:
            self.session.set_status(status, self.cfg.get("status_desc", "") or "")
        elif self.state == "offline" and self.was_online:
            self.reconnect()
        self.refresh_chrome()

    def edit_status_text(self):
        text, ok = ask_text(self.roster, "Подпись статуса", "Текст, который видят собеседники", self.cfg.get("status_desc", "") or "")
        if ok:
            self.set_status(self.my_status, text)

    def _remember_file(self, job):
        person = self.people.get(job["key"])
        if person is None:
            return
        job.setdefault("t", int(time.time()))
        record = {
            "kind": "file",
            "fid": job["id"],
            "mine": not job.get("incoming"),
            "title": job.get("title") or "Файл",
            "size": job.get("size") or 0,
            "t": job["t"],
            "phase": "declined" if job.get("phase") == "closed" else job.get("phase") or "wait",
            "ratio": job.get("ratio") or 0,
            "detail": job.get("detail") or "",
            "paths": [str(path) for path in job.get("paths") or []],
            "incoming": bool(job.get("incoming")),
        }
        self.history.upsert_file(person.account, person.tid, record)
        person.last_text = "Файл: " + record["title"]
        person.last_time = record["t"]
        person.last_mine = record["mine"]
        page = self.chat.page(job["key"], create=False)
        if page is not None:
            page.upsert_file(record)
            if record.get("phase") == "offer":
                QTimer.singleShot(0, page.scroll_down)
        self.person_changed(job["key"])

    def files_for(self, key):
        rows = [job for job in self.files.values() if job["key"] == key and job["phase"] != "closed"]
        rows.sort(key=lambda job: job["order"])
        return rows

    def _touch(self, key):
        page = self.chat.page(key, create=False)
        if page is not None:
            page.refresh()

    def locate_file(self, name: str) -> str:
        leaf = Path(name or "").name
        if not leaf:
            return ""
        root = self._downloads()
        folders = [root]
        if root.is_dir():
            folders.extend(path for path in root.iterdir() if path.is_dir())
        folders.append(Path.home())
        found = [folder / leaf for folder in folders if (folder / leaf).is_file()]
        if not found:
            return ""
        found.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        return str(found[0])

    def _save_root(self) -> Path | None:
        """Папка сохранения. Домашний каталог и общие папки пользователя не чистим."""
        try:
            root = self._downloads().resolve()
        except OSError:
            return None
        home = Path.home().resolve()
        if root == home or root == Path(root.anchor) or home not in root.parents:
            return None
        broad = {
            (home / name).resolve()
            for name in (
                "Загрузки", "Downloads", "Документы", "Documents",
                "Рабочий стол", "Desktop", "Изображения", "Pictures",
                "Видео", "Videos", "Музыка", "Music",
            )
        }
        marker = home / ".config" / "user-dirs.dirs"
        try:
            for line in marker.read_text(encoding="utf-8").splitlines():
                if not line.startswith("XDG_") or "=" not in line:
                    continue
                value = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                if value:
                    broad.add(Path(value).resolve())
        except OSError:
            pass
        if root in broad:
            return None
        return root

    def maintain_downloads(self):
        root = self._save_root()
        if root is None or not root.is_dir():
            return
        busy = set()
        for job in self.files.values():
            if job.get("phase") in ("wait", "progress"):
                for raw in job.get("paths") or []:
                    busy.add(str(Path(raw)))
        months = _cfg_int(self.cfg, "file_keep_months", 3)
        removed = files.purge_older(root, months, busy, self.history.received_files())
        limit_gb = _cfg_int(self.cfg, "folder_warn_gb", 5)
        total = files.folder_size(root)
        warn = False
        if limit_gb > 0:
            limit = limit_gb * 1024 * 1024 * 1024
            over = total >= limit
            if not over:
                if self.cfg.get("folder_warn_over"):
                    self.cfg["folder_warn_over"] = False
                    self.cfg.save()
            elif not (self.cfg.get("folder_warn_over") and int(self.cfg.get("folder_warn_gb_sent") or 0) == limit_gb):
                self.cfg["folder_warn_over"] = True
                self.cfg["folder_warn_gb_sent"] = limit_gb
                self.cfg.save()
                warn = True
        notes = []
        if removed:
            notes.append(f"Удалены файлы старше {months} мес.: {removed}.")
        if warn:
            notes.append(f"Папка сохранения заняла {files.human_size(total)}. Порог — {limit_gb} ГБ.")
        if not notes:
            return
        title = "Папка сохранения заполнена" if warn else "Bimoid"
        text = " ".join(notes)
        if self.tray is not None:
            kind = QSystemTrayIcon.Warning if warn else QSystemTrayIcon.Information
            self.tray.showMessage(title, text, kind, 8000)
        else:
            self.flash(text)

    def _downloads(self) -> Path:
        custom = (self.cfg.get("download_dir") or "").strip()
        if custom:
            return Path(custom)
        dirs = Path.home() / ".config" / "user-dirs.dirs"
        try:
            for line in dirs.read_text(encoding="utf-8").splitlines():
                if line.startswith("XDG_DOWNLOAD_DIR="):
                    value = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(Path.home()))
                    return Path(value) / "Bimoid"
        except OSError:
            pass
        for name in ("Загрузки", "Downloads"):
            path = Path.home() / name
            if path.is_dir():
                return path / "Bimoid"
        return Path.home() / "Загрузки" / "Bimoid"

    def _cancel_files(self):
        for job in list(self.files.values()):
            thread = job.get("thread")
            if thread is not None and job["phase"] not in ("done", "error", "closed"):
                thread.cancel()
            job["phase"] = "closed"

    def accept_file(self, fid):
        job = self.files.get(fid)
        if job is None or job["phase"] != "offer" or self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return
        offer = job["offer"]
        account = offer["account"]

        def answer(unique, code, host, port):
            if self.session is not None:
                self.session.file_answer(account, unique, code, host, port)

        def control(unique, code):
            if self.session is not None:
                self.session.file_control(account, unique, code)

        folder = self._save_folder(account)
        worker = files.Receiver(self.file_events, self.session.account, self.session.local_ip(), offer, folder, answer, control)
        job["thread"] = worker
        job["phase"] = "wait"
        job["detail"] = "Подключение…"
        worker.start()
        self._touch(job["key"])

    def decline_file(self, fid):
        job = self.files.get(fid)
        if job is None or job["phase"] != "offer":
            return
        offer = job["offer"]
        if self.session is not None:
            self.session.file_answer(offer["account"], offer["unique"], files.DECLINE, "", 0)
        job["phase"] = "declined"
        job["detail"] = "Отклонён"
        self._remember_file(job)

    def cancel_file(self, fid):
        job = self.files.get(fid)
        thread = job.get("thread") if job else None
        if thread is not None:
            thread.cancel()

    def _save_folder(self, account: str) -> Path:
        if self.cfg.get("ask_save"):
            chosen = QFileDialog.getExistingDirectory(self.roster, "Куда сохранить файл", str(self._downloads()))
            if chosen:
                return Path(chosen)
        return self._downloads()

    def _file_paths(self, fid) -> list:
        job = self.files.get(fid)
        if job and job.get("paths"):
            return list(job["paths"])
        for page in self.chat.pages.values():
            widget = page.file_cards.get(fid)
            record = getattr(widget, "record", None)
            if record and record.get("paths"):
                return list(record["paths"])
        return []

    def activate_file(self, fid):
        job = self.files.get(fid)
        phase = job.get("phase") if job else ""
        if phase == "offer":
            self.accept_file(fid)
            return
        if phase in ("wait", "progress"):
            self.cancel_file(fid)
            return
        paths = [path for path in self._file_paths(fid) if path]
        if not paths:
            title = ""
            for page in self.chat.pages.values():
                widget = page.file_cards.get(fid)
                record = getattr(widget, "record", None)
                if record:
                    title = record.get("title") or ""
                    break
            found = self.locate_file(title)
            if found:
                self._launch_path(found)
                return
            folder = self._downloads()
            folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            self.flash(f"Файла нет в {folder}")
            return
        if len(paths) == 1 and Path(paths[0]).is_file():
            self._launch_path(paths[0])
            return
        folder = paths[0] if Path(paths[0]).is_dir() else str(Path(paths[0]).parent)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def file_menu(self, fid, pos):
        job = self.files.get(fid)
        phase = job.get("phase") if job else "done"
        paths = self._file_paths(fid)
        menu = QMenu(self.roster)
        if len(paths) == 1 and Path(paths[0]).is_file():
            menu.addAction("Открыть файл", lambda: self._launch_path(paths[0]))
        if paths:
            menu.addAction("Показать в папке", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(paths[0]).parent if Path(paths[0]).is_file() else paths[0]))))
        if phase == "offer":
            menu.addAction("Принять", lambda: self.accept_file(fid))
            menu.addAction("Отклонить", lambda: self.decline_file(fid))
        elif phase in ("wait", "progress"):
            menu.addAction("Отменить", lambda: self.cancel_file(fid))
        menu.exec_(pos)

    def _launch_path(self, path: str):
        target = Path(path)
        if not target.exists():
            self.flash("Файла уже нет на этом компьютере")
            return
        ext = target.suffix.lower()
        risky = {".exe", ".bat", ".cmd", ".com", ".msi", ".scr", ".ps1", ".sh", ".desktop", ".apk"}
        remembered = set(self.cfg.get("no_warn_ext") or [])
        if ext in risky and ext not in remembered:
            box = QMessageBox(self.roster)
            box.setWindowTitle("Bimoid")
            box.setText(f"Открыть {target.name}?")
            box.setInformativeText("Это программа. Её запуск может быть небезопасен.")
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            check = QCheckBox(f"Больше не спрашивать для {ext}")
            box.setCheckBox(check)
            if box.exec_() != QMessageBox.Yes:
                return
            if check.isChecked():
                remembered.add(ext)
                self.cfg["no_warn_ext"] = sorted(remembered)
                self.cfg.save()
        elif not ext:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def open_file(self, fid):
        job = self.files.get(fid)
        if not job or not job.get("paths"):
            return
        target = job["paths"][0] if len(job["paths"]) == 1 else str(Path(job["paths"][0]).parent)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def send_files(self, key):
        person = self.people.get(key)
        if person is None:
            return
        if self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return
        if not self.session.ft_enabled:
            QMessageBox.information(self.chat, "Bimoid", "Сервер отключил передачу файлов.")
            return
        paths, _chosen = QFileDialog.getOpenFileNames(self.chat, "Отправить файлы")
        paths = [Path(path) for path in paths if Path(path).is_file()]
        if paths:
            self.send_paths(key, paths)

    def send_screenshot(self, key):
        if self.people.get(key) is None or getattr(self, "_shooting", False):
            return
        if self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return
        if not self.session.ft_enabled:
            QMessageBox.information(self.chat, "Bimoid", "Сервер отключил передачу файлов.")
            return
        from bimoid_gko.chat import EmojiBox
        from bimoid_gko.shot import capture_screen

        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, EmojiBox) and widget.isVisible():
                widget.hide()
        windows = []
        for obj in (self.roster, self.chat):
            if obj is None:
                continue
            window = obj.window()
            if window is not None and window.isVisible() and window not in windows:
                windows.append(window)
        self._shooting = True
        self._shot_ui = {}

        def finish(image):
            self._shooting = False
            if image is None:
                return
            if image.isNull():
                self.flash("Не удалось снять экран")
                return
            folder = self._downloads()
            folder.mkdir(parents=True, exist_ok=True)
            path = files.place(folder, time.strftime("Снимок-%Y%m%d-%H%M%S.png"))
            if not image.save(str(path), "PNG"):
                self.flash("Не удалось записать снимок")
                return
            self.send_paths(key, [path])

        capture_screen(windows, finish, self._shot_ui)

    def send_paths(self, key, paths):
        person = self.people.get(key)
        if person is None:
            return
        if self.session is None or self.state != "online":
            self.flash("Нет связи с сервером")
            return
        if not self.session.ft_enabled:
            QMessageBox.information(self.chat, "Bimoid", "Сервер отключил передачу файлов.")
            return
        paths = [Path(path) for path in paths if Path(path).is_file()]
        if not paths:
            return
        account = person.account

        def ask(unique, count, total, name, host, port, proxy_host, proxy_port):
            if self.session is not None:
                self.session.file_ask(account, unique, count, total, name, host, port, proxy_host, proxy_port)

        def control(unique, code):
            if self.session is not None:
                self.session.file_control(account, unique, code)

        worker = files.Sender(
            self.file_events, self.session.account, self.session.local_ip(), account, paths,
            (self.session.proxy_host, self.session.proxy_port), ask, control,
        )
        title = paths[0].name if len(paths) == 1 else f"{paths[0].name} и ещё {len(paths) - 1}"
        self._file_order += 1
        self.files[worker.id] = {
            "id": worker.id,
            "key": person.key(),
            "title": title,
            "detail": "Ожидание ответа…",
            "phase": "wait",
            "ratio": 0,
            "paths": [],
            "thread": worker,
            "order": self._file_order,
            "incoming": False,
        }
        self.files[worker.id]["paths"] = [str(path) for path in paths]
        self.files[worker.id]["size"] = sum(path.stat().st_size for path in paths)
        self.files[worker.id]["t"] = int(time.time())
        worker.start()
        self.open_chat(person.key())
        self._remember_file(self.files[worker.id])

    def answer_auth(self, key, code: int):
        person = self.people.get(key)
        if person is None or not self.session_call("auth_reply", person.account, code, person.tid):
            return
        person.auth_reason = None
        self.system_line(person, "Вы разрешили авторизацию" if code == 1 else "Вы отклонили авторизацию")
        self.person_changed(key, resort=True)

    def show_info(self, key):
        person = self.people.get(key)
        if person is None:
            return
        if self.session_call("request_details", person.account, person.tid):
            self.pending_info = key

    def add_contact_dialog(self, account: str = ""):
        if self.state != "online":
            self.flash("Нет связи с сервером")
            return
        parent = self.search_dialog or self.roster
        dialog = AddContactDialog(parent, self.groups, account if isinstance(account, str) else "")
        if dialog.exec_() != QDialog.Accepted:
            return
        login, name, gid, ask = dialog.values()
        if (login.lower(), -1) in self.people and not self.people[(login.lower(), -1)].temporary:
            QMessageBox.information(parent, "Bimoid", f"{login} уже есть в списке контактов.")
            return
        self.session_call("add_contact", login, name, gid)
        if ask:
            self.session_call("auth_request", login, "Прошу добавить меня в список контактов", -1)

    def add_group_dialog(self):
        if self.state != "online":
            self.flash("Нет связи с сервером")
            return
        name, ok = ask_text(self.roster, "Новая группа", "Название группы", ok_text="Создать")
        if ok and name:
            self.session_call("add_group", name)

    def rename_group_dialog(self, gid):
        name, ok = ask_text(self.roster, "Группа", "Новое название", self.groups.get(gid, ""))
        if ok and name:
            self.session_call("rename_group", gid, name)

    def delete_group(self, gid):
        title = self.groups.get(gid, "")
        if QMessageBox.question(self.roster, "Удалить группу", f"Удалить группу «{title}»?\nСервер откажет, если в группе есть контакты.") == QMessageBox.Yes:
            self.session_call("delete_group", gid)

    def contact_menu(self, key, parent, in_chat: bool = False) -> QMenu:
        person = self.people.get(key)
        menu = QMenu(parent)
        if person is None:
            return menu
        if not in_chat:
            menu.addAction("Написать сообщение", lambda: self.open_chat(key))
        menu.addAction("Отправить файл…", lambda: self.send_files(key))
        menu.addAction("Сведения о контакте", lambda: self.show_info(key))
        menu.addSeparator()
        if person.temporary or not person.item_id:
            menu.addAction("Добавить в контакты…", lambda: self.add_contact_dialog(person.account))
        else:
            menu.addAction("Переименовать…", lambda: self.rename_contact(key))
            move = menu.addMenu("Переместить в группу")
            target = move.addAction("Без группы", lambda: self.session_call("move_contact", person.pack(), 0))
            target.setEnabled(person.group_id != 0)
            for gid, name in sorted(self.groups.items(), key=lambda it: it[1].casefold()):
                act = move.addAction(name, lambda g=gid: self.session_call("move_contact", person.pack(), g))
                act.setEnabled(person.group_id != gid)
            menu.addAction("Запросить авторизацию…", lambda: self.ask_auth(key))
            if person.privacy == 3:
                menu.addAction("Убрать из игнора", lambda: self.session_call("set_privacy", person.pack(), 0))
            else:
                menu.addAction("Игнорировать", lambda: self.session_call("set_privacy", person.pack(), 3))
        menu.addSeparator()
        menu.addAction("Очистить историю", lambda: self.clear_history(key))
        if not person.temporary and person.item_id:
            menu.addAction("Удалить контакт", lambda: self.delete_contact(key))
        return menu

    def rename_contact(self, key):
        person = self.people.get(key)
        if person is None:
            return
        name, ok = ask_text(self.roster, "Переименовать", "Имя в списке контактов", person.name)
        if ok and name:
            self.session_call("rename_contact", person.pack(), name)

    def ask_auth(self, key):
        person = self.people.get(key)
        if person is None:
            return
        text, ok = ask_text(self.roster, "Запрос авторизации", "Сообщение", "Прошу добавить меня в список контактов", "Отправить")
        if ok:
            self.session_call("auth_request", person.account, text, person.tid)

    def delete_contact(self, key):
        person = self.people.get(key)
        if person is None:
            return
        if QMessageBox.question(self.roster, "Удалить контакт", f"Удалить {person.name} из списка контактов?\nИстория переписки останется на компьютере.") == QMessageBox.Yes:
            self.session_call("delete_contact", person.pack())

    def clear_history(self, key):
        person = self.people.get(key)
        if person is None:
            return
        if QMessageBox.question(self.roster, "Очистить историю", f"Удалить переписку с {person.name} на этом компьютере?") != QMessageBox.Yes:
            return
        self.volatile.pop(key, None)
        self.history.clear(person.account, person.tid)
        person.last_text = ""
        person.last_time = 0
        page = self.chat.page(key, create=False)
        if page is not None:
            page.clear_feed()
        self.person_changed(key, resort=True)

    def open_search(self):
        if self.state != "online":
            self.flash("Нет связи с сервером")
            return
        if self.search_dialog is None:
            self.search_dialog = SearchDialog(self)
        self.search_dialog.show()
        self.search_dialog.raise_()

    def open_own(self):
        if self.state != "online" or self.session is None:
            self.flash("Нет связи с сервером")
            return
        dialog = OwnDialog(self.roster)
        self.own_dialog = dialog
        if self.own_info:
            dialog.fill(self.own_info)
        self.session.request_own_details()
        if dialog.exec_() != QDialog.Accepted:
            return
        if self.session and self.state == "online":
            self.session.update_details(dialog.values())
        else:
            self.flash("Соединение потеряно. Изменения профиля не сохранены.")

    def open_transports(self):
        if self.state != "online" or self.session is None:
            self.flash("Нет связи с сервером")
            return
        if not self.transports:
            self.flash("На этом сервере транспорты не установлены" if not self.tp_catalog else "В списке нет транспортов")
            return
        menu = QMenu(self.roster)
        for item in self.transports.values():
            title = item.get("name") or item.get("account") or "Транспорт"
            menu.addAction(title, lambda _checked=False, current=dict(item): self.connect_transport(current))
        menu.exec_(self.roster.menu_btn.mapToGlobal(self.roster.menu_btn.rect().bottomLeft()))

    def connect_transport(self, item):
        dialog = TransportDialog(self.roster, item)
        if dialog.exec_() != QDialog.Accepted or self.session is None:
            return
        live = self.transports.get(int(item["item_id"]), item)
        blob = live.get("settings")
        if not blob:
            self.flash("Сервер ещё не прислал параметры этого транспорта")
            return
        values = dialog.values()
        self.session.transport_settings(int(item["item_id"]), values["password"], values["host"], values["port"], blob)

    def search_messages(self, key=None):
        if self.history is None:
            return
        dialog = MessageSearch(self, key)
        if dialog.exec_() == QDialog.Accepted and dialog.history is self.history:
            target, mid = dialog.hit
            rows = self.history.context(target, mid)
            if not any(row_id == mid for row_id, _ in rows):
                self.flash("Сообщение уже удалено")
                return
            self.ensure(*target)
            self.open_chat(target)
            self.chat.page(target).show_context(rows, mid)
        dialog.deleteLater()

    def open_settings(self):
        dialog = SettingsDialog(self.roster, self.cfg)
        if dialog.exec_() == QDialog.Accepted:
            self.apply_settings(dialog)
        dialog.deleteLater()

    def apply_window_options(self):
        visible = self.roster.isVisible()
        self.roster.setWindowFlag(Qt.WindowStaysOnTopHint, bool(self.cfg.get("on_top")))
        self.roster.setWindowOpacity(_cfg_int(self.cfg, "opacity", 100) / 100)
        if visible:
            self.roster.show()

    def apply_settings(self, dialog):
        prefs = ("popup_typing", "notify", "notify_persistent", "preview", "known_only", "inactive_only", "quiet_popups")
        previous = tuple(self.cfg.get(k) for k in prefs)
        security = ("contacts_only", "challenge", "question", "answers", "transport_only")
        filters = tuple(self.cfg.get(k) for k in security)
        dialog.apply()
        self.desktop.configure()
        dialog.key_status.setText(self.desktop.error)
        if filters != tuple(self.cfg.get(k) for k in security):
            self.waiting.clear()
            self.verified.clear()
        if previous != tuple(self.cfg.get(k) for k in prefs):
            self.toasts.close_for(None)
        if self.session:
            self.session.auto_reconnect = self.cfg.get("reconnect", True)
        self.apply_look()
        self.apply_layout()
        self.apply_window_options()
        self.login_win.autostart.setChecked(store.autostart_enabled())
        self.login_win.autologin.setChecked(bool(self.cfg.get("autologin")))
        self.roster.offline_action.setChecked(bool(self.cfg.get("show_offline", True)))
        self.roster.schedule()
        self.maintain_downloads()

    def open_about(self):
        AboutDialog(self.roster, lambda: self.check_updates(True)).exec_()

    def check_updates(self, manual: bool = True):
        if self._update_busy:
            return
        self._update_busy = True

        def work():
            try:
                info = updates.latest()
            except Exception:
                info = {"tag": "", "url": updates.PAGE, "error": "Не удалось связаться с GitHub"}
            info["manual"] = bool(manual)
            self.update_events.put(("update_result", info))

        threading.Thread(target=work, name="bimoid-update", daemon=True).start()

    def ev_update_result(self, info: dict):
        self._update_busy = False
        if self.quitting:
            return
        manual = bool(info.get("manual"))
        tag = info.get("tag") or ""
        url = info.get("url") or updates.PAGE
        found = updates.newer(tag, __version__)
        if not manual and (info.get("error") or not found or self.cfg.get("update_seen") == tag):
            return
        if info.get("error"):
            text = "Не удалось проверить обновление."
            detail = "Откройте страницу релизов вручную."
        elif found:
            text = f"Доступна версия {tag}."
            detail = f"Сейчас установлена {__version__}."
        else:
            text = f"Установлена последняя версия {__version__}."
            detail = ""
        parent = self.roster if self.roster.isVisible() else self.login_win
        box = QMessageBox(parent)
        box.setWindowTitle("Обновление")
        box.setText(text)
        if detail:
            box.setInformativeText(detail)
        open_btn = box.addButton("Страница релизов", QMessageBox.ActionRole)
        box.addButton("Закрыть", QMessageBox.RejectRole)
        box.exec_()
        if found and tag:
            self.cfg["update_seen"] = tag
            self.cfg.save()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl(url))

    # ---------- уведомления и значок у часов

    def allow_popup(self, person):
        if not self.cfg.get("notify", True):
            return False
        if self.cfg.get("quiet_popups") and self.my_status in (8, 9, 10):
            return False
        if self.cfg.get("known_only") and person.temporary:
            return False
        window = self.roster if self.joined else self.chat
        return not (self.cfg.get("inactive_only") and window.isActiveWindow() and
                    not window.isMinimized() and self.chat.current_key() is not None)

    def contact_event(self, person, event, text):
        if person.temporary:
            return
        self.play_sound(event)
        if self.cfg.get("popup_" + event) and not person.unread and self.allow_popup(person):
            self.toasts.show(person.key(), person.name, text,
                             avatar(person.name, person.account, 40, person.status, person.avatar_path()))

    def show_popup(self, person, text, persistent):
        preview = text if self.cfg.get("preview", True) else "Новое сообщение"
        self.toasts.show(
            person.key(), person.name, preview,
            avatar(person.name, person.account, 40, person.status, person.avatar_path()),
            persistent=persistent,
        )

    def notify(self, person, text: str, message=False):
        shown = self.allow_popup(person)
        auto_read = shown and message and self.cfg.get("read_on_popup")
        if auto_read:
            self.mark_read(person.key(), keep_popups=True)
        if shown:
            self.show_popup(person, text, self.cfg.get("notify_persistent", False) and not auto_read)
        self.play_sound()
        if not auto_read and self.cfg.get("task_alert", True):
            target = self.chat if self.chat.isVisible() else self.roster
            QApplication.alert(target, 0)

    def play_sound(self, event="message", preview_volume=None):
        if preview_volume is None:
            if not self.cfg.get("sound", True) or not self.cfg.get("sound_" + event, event == "message"):
                return
            if self.cfg.get("quiet_sounds") and self.my_status in (8, 9, 10):
                return
            volume = _cfg_int(self.cfg, "volume", 100)
        else:
            volume = preview_volume
        volume = max(0, min(100, volume))
        if not volume:
            return
        now = time.time()
        if preview_volume is None and event != "message" and now - self.last_sound < 1.5:
            return
        self.last_sound = now
        name = {"sent": "complete", "online": "service-login", "offline": "service-logout",
                "service": "message"}.get(event, "message-new-instant")
        path = f"/usr/share/sounds/freedesktop/stereo/{name}.oga"
        if Path(path).exists():
            if QProcess.startDetached("pw-play", [f"--volume={volume/100:.2f}", path]):
                return
            if QProcess.startDetached("paplay", [f"--volume={int(volume*65536/100)}", path]):
                return
        db = 20 * math.log10(volume / 100)
        QProcess.startDetached("canberra-gtk-play", ["-i", name, "--property", f"canberra.volume={db:.2f}"])

    def tray_available(self) -> bool:
        return self.tray is not None and self.tray.isVisible()

    def hint_tray(self):
        if self.tray and not self.cfg.get("tray_hint"):
            self.tray.showMessage("Bimoid продолжает работать", "Окно свёрнуто к часам. Чтобы выйти, нажмите на значок правой кнопкой.", QSystemTrayIcon.Information, 5000)
            self.cfg["tray_hint"] = True
            self.cfg.save()

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self.tray_icons[0], self)
        menu = QMenu()
        menu.addAction("Открыть Bimoid", self.reveal)
        status = menu.addMenu("Статус")
        for code, title in OWN_STATUSES:
            act = status.addAction(status_dot(code), title)
            act.triggered.connect(lambda _c=False, s=code: self.set_status(s))
        menu.addSeparator()
        menu.addAction("Проверить обновление…", lambda: self.check_updates(True))
        menu.addAction("Настройки…", self.open_settings)
        menu.addAction("Выход", self.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self.tray_clicked)
        tray.messageClicked.connect(self.reveal)
        tray.setToolTip("Bimoid")
        tray.show()
        self._tray_menu = menu
        self.tray = tray
        self._tray_click_at = 0.0

    def tray_clicked(self, reason):
        if reason not in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            return
        # Двойной щелчок по значку у часов приходит двумя событиями подряд.
        now = time.monotonic()
        if now - self._tray_click_at < 0.5:
            return
        self._tray_click_at = now
        unread = [p for p in self.people.values() if p.unread]
        if unread:
            unread.sort(key=lambda p: -p.last_time)
            self.open_chat(unread[0].key())
        elif self.roster.isVisible() and self.roster.isActiveWindow():
            self.roster.hide()
        else:
            self.reveal()

    def _blink_tray(self):
        self.tray_green = not self.tray_green
        self.tray.setIcon(self.tray_icons[self.tray_green])

    def refresh_tray(self):
        unread = self.unread_total()
        online = self.state == "online"
        if self.tray:
            if not unread or not self.cfg.get("blink", True):
                self.tray_blink.stop()
                self.tray_green = bool(unread)
            elif not self.tray_blink.isActive():
                self.tray_green = True
                self.tray_blink.start()
            self.tray.setIcon(self.tray_icons[self.tray_green])
            status = STATUS_TITLES.get(self.my_status, "В сети") if online else {"connecting": "подключение…", "reconnecting": "нет связи"}.get(self.state, "не в сети")
            tip = f"Bimoid — {status}"
            if unread:
                tip += f"\nНепрочитанных: {unread}"
            self.tray.setToolTip(tip)
        title = self.cfg.get("caption") or "Bimoid"
        self.roster.setWindowTitle(f"{title} ({unread})" if unread else title)
        self.roster.setWindowIcon(app_icon(unread, online))
        self.qapp.setWindowIcon(app_icon(unread, online))

    def refresh_chrome(self):
        self.roster.refresh_profile()
        self.chat.refresh_all()
        self.refresh_tray()


def another_running() -> bool:
    if QLocalSocket is None:
        return False
    probe = QLocalSocket()
    probe.connectToServer(INSTANCE)
    if not probe.waitForConnected(400):
        return False
    probe.write(b"show")
    probe.flush()
    probe.waitForBytesWritten(400)
    probe.disconnectFromServer()
    return True


def serve_instance(app: App):
    if QLocalServer is None:
        return
    server = QLocalServer(app)
    QLocalServer.removeServer(INSTANCE)
    if not server.listen(INSTANCE):
        return

    def incoming():
        sock = server.nextPendingConnection()
        if sock is not None:
            app.reveal()
            sock.disconnectFromServer()

    server.newConnection.connect(incoming)
    app._instance_server = server


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    qapp = QApplication(argv)
    install_russian(qapp)
    qapp.setApplicationName("Bimoid")
    qapp.setOrganizationName(__org__)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setDesktopFileName("bimoid-gko")
    cfg = store.Config()
    theme.apply(qapp, cfg.get("theme", "light"), cfg.get("font_family") or "", float(cfg.get("font_size", 10) or 10))
    qapp.setWindowIcon(app_icon())
    if another_running():
        return 0
    app = App(qapp, autostart="--autostart" in argv)
    serve_instance(app)
    return qapp.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
