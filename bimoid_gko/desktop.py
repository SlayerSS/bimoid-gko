"""Глобальные сочетания и автоматический статус в сеансе X11."""

from __future__ import annotations

import ctypes as C
import os
from PyQt5.QtCore import QSocketNotifier, QTimer
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QApplication

KEYS = (
    ("contacts", "Список контактов", "Ctrl+Shift+A"),
    ("messages", "Окно переписки", "Ctrl+Shift+M"),
    ("unread", "Открыть непрочитанное", "Ctrl+Shift+I"),
    ("hide", "Скрыть окна Bimoid", "Ctrl+F12"),
)


class IdleInfo(C.Structure):
    _fields_ = [("window", C.c_ulong), ("state", C.c_int), ("kind", C.c_int),
                ("until", C.c_ulong), ("idle", C.c_ulong), ("mask", C.c_ulong)]


class Desktop:
    def __init__(self, app):
        self.app = app
        self.display = self.notifier = None
        self.bindings = {}
        self.auto = None
        self.timer = QTimer(app)
        self.timer.timeout.connect(self.update)
        self.timer.start(5000)
        self.idle = None
        self.error = ""
        if QApplication.platformName() != "xcb" or os.getenv("XDG_SESSION_TYPE") == "wayland":
            self.error = "Глобальные сочетания и автоматические статусы недоступны в этом сеансе."
            return
        try:
            from Xlib.display import Display
            self.display = Display()
            self.root = self.display.screen().root
            self.notifier = QSocketNotifier(self.display.fileno(), QSocketNotifier.Read, app)
            self.notifier.activated.connect(self.dispatch)
        except Exception:
            self.error = "Глобальные сочетания и автоматические статусы недоступны на этом компьютере."
            return
        try:
            x11 = C.CDLL("libX11.so.6")
            x11.XOpenDisplay.restype = C.c_void_p
            self.conn = C.c_void_p(x11.XOpenDisplay(None))
            if self.conn:
                self.idle = C.CDLL("libXss.so.1").XScreenSaverQueryInfo
                self.idle.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(IdleInfo)]
                self.idle.restype = C.c_int
        except (OSError, AttributeError):
            pass
        self.configure()

    def configure(self):
        if not self.display:
            return
        from Xlib import X, XK, error
        self.error = ""
        self.root.ungrab_key(X.AnyKey, X.AnyModifier)
        self.bindings.clear()
        for action, title, default in KEYS:
            if not self.app.cfg.get("hot_" + action):
                continue
            seq = self.app.cfg.get("key_" + action, default)
            fields = QKeySequence(seq).toString(QKeySequence.PortableText).split("+")
            mods = {"Ctrl": X.ControlMask, "Shift": X.ShiftMask, "Alt": X.Mod1Mask, "Meta": X.Mod4Mask}
            mask = sum(mods.get(m, 0) for m in fields[:-1])
            key = self.display.keysym_to_keycode(XK.string_to_keysym(fields[-1]))
            if not key or not mask or (key, mask) in self.bindings:
                self.error += f"Не назначено: {title}. "
                continue
            catch = error.CatchError(error.BadAccess)
            locks = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)
            for lock in locks:
                self.root.grab_key(key, mask | lock, False, X.GrabModeAsync, X.GrabModeAsync, onerror=catch)
            self.display.sync()
            if catch.get_error():
                for lock in locks:
                    self.root.ungrab_key(key, mask | lock)
                self.error += f"Сочетание {seq} занято. "
            else:
                self.bindings[key, mask] = action
        self.display.flush()

    def dispatch(self, *_):
        from Xlib import X
        while self.display.pending_events():
            event = self.display.next_event()
            if event.type != X.KeyPress or QApplication.activeModalWidget():
                continue
            action = self.bindings.get((event.detail, event.state & ~(X.LockMask | X.Mod2Mask)))
            app = self.app
            if action == "hide" and app.tray_available():
                for win in (app.chat, app.roster, app.login_win):
                    win.hide()
                app.toasts.close_for(None)
            elif action == "contacts":
                if app.roster.isVisible() and app.tray_available():
                    app.roster.hide()
                else:
                    app.reveal()
            elif action == "messages":
                if app.joined or not app.chat.pages:
                    app.reveal()
                elif app.chat.isVisible():
                    app.chat.hide()
                else:
                    app.present(app.chat)
            elif action == "unread":
                people = [p for p in app.people.values() if p.unread]
                if people:
                    app.open_chat(max(people, key=lambda p: p.last_time).key())

    def fullscreen(self):
        from Xlib import X
        atom = self.display.intern_atom
        try:
            active = self.root.get_full_property(atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
            if active and active.value[0]:
                win = self.display.create_resource_object("window", active.value[0])
                state = win.get_full_property(atom("_NET_WM_STATE"), X.AnyPropertyType)
                return bool(state and atom("_NET_WM_STATE_FULLSCREEN") in state.value)
        except Exception:
            return False
        return False

    def update(self):
        app = self.app
        if not self.display or app.state != "online" or not app.session:
            self.auto = None
            return
        if self.auto is None and app.my_status not in (0, 3, 4, 5):
            return
        cfg = app.cfg
        desired = None
        if self.idle and cfg.get("away_enabled"):
            info = IdleInfo()
            if self.idle(self.conn, self.root.id, C.byref(info)) and info.idle >= cfg.get("away_min", 10)*60000:
                desired = 7
        if cfg.get("busy_fullscreen") and self.fullscreen():
            desired = 9
        if cfg.get("lock_status"):
            try:
                from PyQt5.QtDBus import QDBusConnection, QDBusInterface
                iface = QDBusInterface("org.freedesktop.ScreenSaver", "/ScreenSaver",
                                       "org.freedesktop.ScreenSaver", QDBusConnection.sessionBus())
                iface.setTimeout(300)
                if iface.isValid() and iface.call("GetActive").arguments() == [True]:
                    desired = 8
            except ImportError:
                pass
        if desired is None and self.auto is None:
            return
        if desired is None:
            desired, self.auto = self.auto, None
        elif self.auto is None:
            self.auto = app.my_status
        if desired != app.my_status:
            app.my_status = desired
            app.session.set_status(desired, cfg.get("status_desc", ""))
            app.refresh_chrome()
