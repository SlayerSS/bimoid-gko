"""Мастер установки Bimoid: для одной учётной записи или для всех."""

from __future__ import annotations

import getpass
import os
import pty
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PyQt5.QtCore import QPoint, QPointF, QProcess, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

ICON = "/usr/share/icons/hicolor/256x256/apps/bimoid-gko.png"
BRAND = "#092AD6"
DANGER = "#C10413"
HOME = Path.home()
USER_LIB = HOME / ".local" / "lib" / "bimoid-gko"
USER_BIN = HOME / ".local" / "bin" / "bimoid-gko"
USER_MENU = HOME / ".local" / "share" / "applications" / "bimoid-gko.desktop"
USER_AUTOSTART = HOME / ".config" / "autostart" / "bimoid-gko.desktop"
ICON_ROOT = HOME / ".local" / "share" / "icons" / "hicolor"

QSS = """
QDialog#setup { background: #F4F6FB; }
QWidget#right { background: #F4F6FB; }
QLabel#kicker { color: #092AD6; font-size: 9pt; font-weight: 700; letter-spacing: 0.12em; }
QLabel#h1 { color: #121826; font-size: 22pt; font-weight: 700; }
QLabel#lead { color: #5C6B7A; font-size: 11pt; }
QLabel#item { color: #1C2834; font-size: 11.5pt; }
QLabel#chip { color: #1236E8; background: #E7EEFF; border-radius: 10px; padding: 4px 10px; font-weight: 600; }
QLabel#detail { color: #8A4B52; font-size: 10pt; }
QLineEdit#secret { background: white; color: #121826; border: 1px solid #D5DDEA; border-radius: 12px; padding: 10px 14px; font-size: 12pt; }
QLineEdit#secret:focus { border: 1px solid #092AD6; }
QFrame#account { background: white; border: 1px solid #D5DDEA; border-radius: 12px; }
QFrame#account:hover { border: 1px solid #092AD6; }
QLabel#accountName { color: #121826; font-size: 12pt; background: transparent; border: none; }
QFrame#accountPopInner { background: white; border: 1px solid #D5DDEA; border-radius: 12px; }
QPushButton#accountItem { background: transparent; color: #121826; border: none; border-radius: 8px; padding: 8px 12px; text-align: left; font-size: 12pt; }
QPushButton#accountItem:hover { background: #E7EEFF; }
QFrame#choice { background: white; border: 1px solid #E4E9F2; border-radius: 16px; }
QFrame#choice[on="true"] { background: #F3F6FF; border: 2px solid #092AD6; }
QLabel#tick { background: white; color: transparent; border: 2px solid #C5D0EA; border-radius: 8px; font-size: 14px; font-weight: 700; }
QLabel#tick[on="true"] { background: #092AD6; color: white; border: 2px solid #092AD6; }
QLabel#choiceTitle { color: #121826; font-size: 13pt; font-weight: 700; background: transparent; border: none; }
QLabel#choiceDetail { color: #5C6B7A; font-size: 10.5pt; background: transparent; border: none; }
QCheckBox { color: #1C2834; font-size: 11.5pt; spacing: 8px; }
QProgressBar { border: none; background: #E3EAF6; border-radius: 5px; min-height: 10px; max-height: 10px; }
QProgressBar::chunk { background: #092AD6; border-radius: 5px; }
QPushButton#primary { background: #092AD6; color: white; border: none; border-radius: 12px; padding: 11px 18px; font-weight: 600; font-size: 11pt; }
QPushButton#primary:hover { background: #071EB0; }
QPushButton#primary:disabled { background: #C5D0EA; color: white; }
QPushButton#alt { background: white; color: #092AD6; border: 1px solid #C9D4F5; border-radius: 12px; padding: 11px 18px; font-weight: 600; font-size: 11pt; }
QPushButton#alt:hover { background: #F3F6FF; }
QPushButton#danger { background: white; color: #C10413; border: 1px solid #F0C2C6; border-radius: 12px; padding: 11px 14px; font-weight: 600; font-size: 11pt; }
QPushButton#danger:hover { background: #FFF5F5; }
QPushButton#ghost { background: transparent; color: #5C6B7A; border: none; padding: 11px 12px; font-size: 11pt; }
QPushButton#ghost:hover { color: #121826; }
QCheckBox::indicator { width: 20px; height: 20px; border-radius: 6px; border: 2px solid #C5D0EA; background: white; }
QCheckBox::indicator:checked { background: #092AD6; border: 2px solid #092AD6; image: url(@CHECK@); }
"""


def apply_light(app: QApplication) -> None:
    """Мастер всегда светлый: системная тёмная тема не гасит галочку."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#F4F6FB"))
    pal.setColor(QPalette.WindowText, QColor("#1C2834"))
    pal.setColor(QPalette.Base, QColor("#FFFFFF"))
    pal.setColor(QPalette.AlternateBase, QColor("#F4F6FB"))
    pal.setColor(QPalette.Text, QColor("#121826"))
    pal.setColor(QPalette.Button, QColor("#FFFFFF"))
    pal.setColor(QPalette.ButtonText, QColor("#1C2834"))
    pal.setColor(QPalette.Highlight, QColor(BRAND))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)


def _check_url() -> str:
    path = Path(tempfile.gettempdir()) / "bimoid-setup-check.png"
    image = QImage(36, 36, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#FFFFFF"), 4.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPolyline(QPolygonF([QPointF(9, 18.6), QPointF(15, 24.6), QPointF(27, 11.4)]))
    painter.end()
    image.save(str(path), "PNG")
    return path.as_posix()


def _chevron_url() -> str:
    path = Path(tempfile.gettempdir()) / "bimoid-setup-chevron.png"
    image = QImage(36, 24, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#8B9BB0"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPolyline(QPolygonF([QPointF(8, 7), QPointF(18, 16), QPointF(28, 7)]))
    painter.end()
    image.save(str(path), "PNG")
    return path.as_posix()


def wizard_style() -> str:
    return QSS.replace("@CHECK@", _check_url()).replace("@CHEVRON@", _chevron_url())


def _trim_rel(text: str) -> str:
    text = (text or "").strip()
    if text.endswith(".red80"):
        text = text[: -len(".red80")]
    return text


def _parse(text: str) -> tuple:
    text = _trim_rel(text)
    if "-" not in text:
        return (0, 0, 0), 0
    ver, rel = text.rsplit("-", 1)
    nums = []
    for part in ver.split("."):
        try:
            nums.append(int(part))
        except ValueError:
            nums.append(0)
    while len(nums) < 3:
        nums.append(0)
    try:
        rel_n = int(rel)
    except ValueError:
        rel_n = 0
    return tuple(nums[:3]), rel_n


def package_version(rpm: str) -> str:
    try:
        raw = subprocess.check_output(
            ["rpm", "-qp", "--queryformat", "%{VERSION}-%{RELEASE}", rpm],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return _trim_rel(raw)


def user_version() -> str:
    marker = USER_LIB / "VERSION"
    if marker.is_file():
        return _trim_rel(marker.read_text(encoding="utf-8", errors="replace"))
    return ""


def admin_accounts() -> list[str]:
    """Учётки, которым разрешено ставить программы всем: группы wheel, sudo, astra-admin."""
    found = []
    try:
        lines = Path("/etc/group").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        parts = line.split(":")
        if len(parts) < 4 or parts[0] not in ("wheel", "sudo", "astra-admin"):
            continue
        for name in parts[3].split(","):
            name = name.strip()
            if name and name not in found:
                found.append(name)
    current = getpass.getuser()
    if not found:
        return [current]
    ordered = []
    if current in found:
        ordered.append(current)
    if "user" in found and "user" not in ordered:
        ordered.append("user")
    for name in found:
        if name not in ordered:
            ordered.append(name)
    return ordered


def _status_code(status: int) -> int:
    if os.WIFEXITED(status):
        return os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return 1


def _reap(pid: int) -> int:
    try:
        _done, status = os.waitpid(pid, 0)
    except ChildProcessError:
        return 0
    return _status_code(status)


def run_as_admin(account: str, secret: str, args: list[str]) -> tuple[int, str]:
    """Пароль выбранной учётки. Своя учётка идёт в sudo, чужая — через su, затем sudo."""
    if account == getpass.getuser():
        proc = subprocess.run(
            ["sudo", "-k", "-S", "-p", "", "--", *args],
            input=secret + "\n",
            text=True,
            capture_output=True,
        )
        out = ((proc.stdout or "") + (proc.stderr or "")).replace(secret, "")
        return proc.returncode, out.strip()

    quoted = " ".join(shlex.quote(part) for part in args)
    inner = "printf '%s\\n' BIM_READY; IFS= read -r p; printf '%s\\n' \"$p\" | sudo -k -S -p '' -- " + quoted
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("su", ["su", "-c", inner, account])
    sent_su = False
    sent_sudo = False
    chunks = b""
    deadline = time.time() + 180
    code = 1
    try:
        while time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.3)
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    chunk = b""
                if not chunk:
                    code = _reap(pid)
                    break
                chunks += chunk
                folded = chunks.lower()
                if not sent_su and (b"assword" in folded or "арол".encode() in folded):
                    os.write(fd, secret.encode("utf-8") + b"\n")
                    sent_su = True
                elif sent_su and not sent_sudo and b"BIM_READY" in chunks:
                    os.write(fd, secret.encode("utf-8") + b"\n")
                    sent_sudo = True
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                code = _status_code(status)
                break
        else:
            try:
                os.kill(pid, 15)
            except OSError:
                pass
            code = _reap(pid)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    if not sent_su:
        code = 1
    text = chunks.decode("utf-8", "replace").replace(secret, "")
    clean = []
    for line in text.splitlines():
        if "BIM_READY" in line or "Пароль" in line or "assword" in line:
            continue
        clean.append(line)
    return code, "\n".join(clean).strip()


class SudoJob(QThread):
    done = pyqtSignal(int, str)

    def __init__(self, account: str, secret: str, args: list[str]):
        super().__init__()
        self.account = account
        self.secret = secret
        self.args = args

    def run(self):
        try:
            code, out = run_as_admin(self.account, self.secret, self.args)
        except Exception as exc:
            code, out = 1, str(exc)
        self.secret = ""
        self.done.emit(code, out)


def system_version() -> str:
    try:
        raw = subprocess.check_output(
            ["rpm", "-q", "--queryformat", "%{VERSION}-%{RELEASE}", "bimoid-gko"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    if "not installed" in raw.lower() or "не установлен" in raw.lower():
        return ""
    return _trim_rel(raw)


def clear_shortcuts(home: Path) -> None:
    """Убирает ярлык со стола, из меню и из автозапуска этой домашней папки."""
    desks = []
    dirs = home / ".config" / "user-dirs.dirs"
    if dirs.is_file():
        for line in dirs.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith('XDG_DESKTOP_DIR="'):
                raw = line.split('"', 2)[1].replace("$HOME", str(home))
                desks.append(Path(raw))
    desks.extend((home / "Рабочий стол", home / "Desktop"))
    desks.extend((
        home / ".local" / "share" / "applications",
        home / ".config" / "autostart",
    ))
    seen = set()
    for folder in desks:
        key = str(folder)
        if key in seen:
            continue
        seen.add(key)
        link = folder / "bimoid-gko.desktop"
        if link.is_file():
            link.unlink()
    marker = home / ".config" / "bimoid-gko" / "desktop-shortcut"
    if marker.is_file():
        marker.unlink()


def desktop_dir() -> Path | None:
    dirs = HOME / ".config" / "user-dirs.dirs"
    if dirs.is_file():
        for line in dirs.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith('XDG_DESKTOP_DIR="'):
                raw = line.split('"', 2)[1].replace("$HOME", str(HOME))
                path = Path(raw)
                if path.is_dir():
                    return path
    for name in ("Рабочий стол", "Desktop"):
        path = HOME / name
        if path.is_dir():
            return path
    return None


def _desktop_text(exec_line: str, icon: str, comment: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        "Name=Bimoid\n"
        "GenericName=Мессенджер\n"
        f"Comment={comment}\n"
        f"Exec={exec_line}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Network;InstantMessaging;\n"
        "StartupWMClass=bimoid-gko\n"
    )


class Brand(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedWidth(292)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0, QColor("#1A46F0"))
        grad.setColorAt(1, QColor("#071A78"))
        p.fillRect(self.rect(), grad)
        self._mark(p, 36, 64, 112)
        p.setPen(QColor("#FFFFFF"))
        title = QFont()
        title.setPixelSize(34)
        title.setBold(True)
        p.setFont(title)
        p.drawText(QRectF(36, 196, 220, 46), Qt.AlignLeft | Qt.AlignVCenter, "Bimoid")
        sub = QFont()
        sub.setPixelSize(15)
        p.setFont(sub)
        p.setPen(QColor(255, 255, 255, 210))
        p.drawText(QRectF(36, 242, 230, 36), Qt.AlignLeft | Qt.AlignVCenter, "РЕД ОС и Astra Linux")
        foot = QFont()
        foot.setPixelSize(13)
        p.setFont(foot)
        p.setPen(QColor(255, 255, 255, 180))
        p.drawText(QRectF(36, self.height() - 78, 220, 22), Qt.AlignLeft | Qt.AlignVCenter, "Slayer")
        p.drawText(QRectF(36, self.height() - 54, 230, 22), Qt.AlignLeft | Qt.AlignVCenter, "ГБУ ЯНАО «ГКО»")
        p.end()

    def _mark(self, p: QPainter, x: float, y: float, side: float):
        tile = QPainterPath()
        tile.addRoundedRect(x, y, side, side, side * 0.22, side * 0.22)
        p.fillPath(tile, QColor("#FFFFFF"))
        bubble = QPainterPath()
        inset = side * 0.20
        bw = side - inset * 2
        bh = side * 0.42
        bx, by = x + inset, y + side * 0.24
        bubble.addRoundedRect(bx, by, bw, bh, 14, 14)
        tail = QPainterPath()
        tail.moveTo(bx + bw * 0.18, by + bh - 1)
        tail.lineTo(bx + bw * 0.08, by + bh + side * 0.16)
        tail.lineTo(bx + bw * 0.38, by + bh - 1)
        tail.closeSubpath()
        p.fillPath(bubble, QColor(BRAND))
        p.fillPath(tail, QColor(BRAND))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        dot = side * 0.045
        cy = by + bh * 0.52
        cx = bx + bw / 2
        gap = bw * 0.18
        for i in (-1, 0, 1):
            p.drawEllipse(QPointF(cx + i * gap, cy), dot, dot)


class Choice(QFrame):
    picked = pyqtSignal(str)

    def __init__(self, key: str, title: str, detail: str):
        super().__init__()
        self.key = key
        self._on = False
        self.setObjectName("choice")
        self.setCursor(Qt.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(14)
        self.mark = QLabel("✓")
        self.mark.setObjectName("tick")
        self.mark.setFixedSize(28, 28)
        self.mark.setAlignment(Qt.AlignCenter)
        self.mark.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("choiceTitle")
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.detail = QLabel(detail)
        self.detail.setObjectName("choiceDetail")
        self.detail.setWordWrap(True)
        self.detail.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text.addWidget(self.title)
        text.addWidget(self.detail)
        row.addWidget(self.mark, 0, Qt.AlignVCenter)
        row.addLayout(text, 1)
        self.set_on(False)

    def set_on(self, on: bool):
        self._on = on
        flag = "true" if on else "false"
        self.setProperty("on", flag)
        self.mark.setProperty("on", flag)
        for widget in (self, self.mark):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.picked.emit(self.key)
        super().mousePressEvent(event)


class AccountField(QFrame):
    """Поле учётки без системного списка: рамка не становится квадратной."""

    def __init__(self):
        super().__init__()
        self.setObjectName("account")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(46)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        self._name = QLabel()
        self._name.setObjectName("accountName")
        arrow = QLabel()
        arrow.setPixmap(QPixmap(_chevron_url()).scaled(14, 8, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row.addWidget(self._name, 1)
        row.addWidget(arrow)
        self._names = []
        self._popup = None

    def clear(self):
        self._names = []

    def addItems(self, names):
        self._names = list(names)
        if names and not self._name.text():
            self._name.setText(names[0])

    def setCurrentText(self, text):
        self._name.setText(text)

    def currentText(self):
        return self._name.text()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._open()
        super().mousePressEvent(event)

    def _open(self):
        if not self._names:
            return
        if self._popup is not None:
            self._popup.close()
        popup = QFrame(self.window(), Qt.Popup | Qt.FramelessWindowHint)
        popup.setAttribute(Qt.WA_TranslucentBackground)
        outer = QVBoxLayout(popup)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QFrame()
        inner.setObjectName("accountPopInner")
        inner.setMinimumWidth(self.width())
        items = QVBoxLayout(inner)
        items.setContentsMargins(6, 6, 6, 6)
        items.setSpacing(2)
        for text in self._names:
            button = QPushButton(text)
            button.setObjectName("accountItem")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, picked=text: self._pick(picked))
            items.addWidget(button)
        outer.addWidget(inner)
        popup.adjustSize()
        popup.move(self.mapToGlobal(QPoint(0, self.height() + 6)))
        popup.show()
        self._popup = popup

    def _pick(self, text):
        self._name.setText(text)
        if self._popup is not None:
            self._popup.close()


class Installer(QDialog):
    def __init__(self, rpm: str):
        super().__init__()
        self.rpm = rpm
        self.package = package_version(rpm) or Path(rpm).name
        self.user_ver = user_version()
        self.system_ver = system_version()
        self.login_name = getpass.getuser()
        self.action = "install"
        self.scope = "user"
        self.busy = False
        self.proc: QProcess | None = None
        self.setObjectName("setup")
        self.setWindowTitle("Bimoid")
        self.setStyleSheet(wizard_style())
        self.setMinimumSize(900, 540)
        self.resize(920, 560)
        if Path(ICON).is_file():
            self.setWindowIcon(QIcon(QPixmap(ICON)))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(Brand())
        right = QWidget()
        right.setObjectName("right")
        col = QVBoxLayout(right)
        col.setContentsMargins(36, 28, 28, 20)
        col.setSpacing(0)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome())
        self.stack.addWidget(self._build_confirm())
        self.stack.addWidget(self._build_progress())
        self.stack.addWidget(self._build_done())
        col.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.btn_back = self._button("Назад", "ghost")
        self.btn_remove = self._button("Удалить", "danger")
        self.btn_primary = self._button("Установить", "primary")
        self.btn_retry = self._button("Повторить", "primary")
        self.btn_finish = self._button("Готово", "primary")
        foot.addWidget(self.btn_back)
        foot.addStretch(1)
        foot.addWidget(self.btn_remove)
        foot.addWidget(self.btn_retry)
        foot.addWidget(self.btn_primary)
        foot.addWidget(self.btn_finish)
        col.addLayout(foot)
        root.addWidget(right, 1)

        self.btn_back.clicked.connect(self._show_welcome)
        self.btn_remove.clicked.connect(self._ask_remove_selected)
        self.btn_primary.clicked.connect(self._on_primary)
        self.btn_retry.clicked.connect(self._retry)
        self.btn_finish.clicked.connect(self._finish)
        self._show_welcome()

    def _button(self, text: str, kind: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName(kind)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(44)
        return btn

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.w_kicker = QLabel("УСТАНОВКА")
        self.w_kicker.setObjectName("kicker")
        self.w_title = QLabel("Куда поставить Bimoid")
        self.w_title.setObjectName("h1")
        self.w_lead = QLabel()
        self.w_lead.setObjectName("lead")
        self.w_lead.setWordWrap(True)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_user = QLabel()
        self.chip_user.setObjectName("chip")
        self.chip_all = QLabel()
        self.chip_all.setObjectName("chip")
        chips.addWidget(self.chip_user, 0, Qt.AlignLeft)
        chips.addWidget(self.chip_all, 0, Qt.AlignLeft)
        chips.addStretch(1)
        self.choice_user = Choice(
            "user",
            "Только мне",
            f"В домашнюю папку учётной записи {self.login_name}. Пароль не нужен.",
        )
        self.choice_all = Choice(
            "system",
            "Всем на компьютере",
            "В общие папки, чтобы программа была у каждой учётной записи. Нужен пароль учётки с правами, её можно выбрать.",
        )
        self.choice_user.picked.connect(self._pick)
        self.choice_all.picked.connect(self._pick)
        self.w_note = QLabel("Переписка остаётся у того, кто ею пользовался.")
        self.w_note.setObjectName("lead")
        self.w_note.setWordWrap(True)
        lay.addWidget(self.w_kicker)
        lay.addWidget(self.w_title)
        lay.addWidget(self.w_lead)
        lay.addLayout(chips)
        lay.addSpacing(8)
        lay.addWidget(self.choice_user)
        lay.addWidget(self.choice_all)
        lay.addSpacing(4)
        lay.addWidget(self.w_note)
        lay.addStretch(1)
        return page

    def _build_confirm(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.c_kicker = QLabel("УДАЛЕНИЕ")
        self.c_kicker.setObjectName("kicker")
        self.c_kicker.setStyleSheet(f"color: {DANGER};")
        self.c_title = QLabel("Удалить Bimoid?")
        self.c_title.setObjectName("h1")
        self.c_lead = QLabel()
        self.c_lead.setObjectName("lead")
        self.c_lead.setWordWrap(True)
        lay.addWidget(self.c_kicker)
        lay.addWidget(self.c_title)
        lay.addWidget(self.c_lead)
        lay.addStretch(1)
        return page

    def _build_progress(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(14)
        self.p_kicker = QLabel("УСТАНОВКА")
        self.p_kicker.setObjectName("kicker")
        self.p_title = QLabel("Запись файлов")
        self.p_title.setObjectName("h1")
        self.p_lead = QLabel()
        self.p_lead.setObjectName("lead")
        self.p_lead.setWordWrap(True)
        self.account_label = QLabel("Учётная запись")
        self.account_label.setObjectName("lead")
        self.account_box = AccountField()
        self.account_label.hide()
        self.account_box.hide()
        self.pass_edit = QLineEdit()
        self.pass_edit.setObjectName("secret")
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.setPlaceholderText("Пароль")
        self.pass_edit.returnPressed.connect(self._submit_password)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.detail = QLabel()
        self.detail.setObjectName("detail")
        self.detail.setWordWrap(True)
        lay.addWidget(self.p_kicker)
        lay.addWidget(self.p_title)
        lay.addWidget(self.p_lead)
        lay.addWidget(self.account_label)
        lay.addWidget(self.account_box)
        lay.addWidget(self.pass_edit)
        lay.addWidget(self.bar)
        lay.addWidget(self.detail)
        lay.addStretch(1)
        return page

    def _build_done(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(12)
        kicker = QLabel("ГОТОВО")
        kicker.setObjectName("kicker")
        self.d_title = QLabel("Bimoid установлен")
        self.d_title.setObjectName("h1")
        self.d_lead = QLabel()
        self.d_lead.setObjectName("lead")
        self.d_lead.setWordWrap(True)
        self.launch = QCheckBox("Запустить Bimoid")
        self.launch.setChecked(True)
        lay.addWidget(kicker)
        lay.addWidget(self.d_title)
        lay.addWidget(self.d_lead)
        lay.addSpacing(8)
        lay.addWidget(self.launch)
        lay.addStretch(1)
        return page

    def _refresh_versions(self):
        self.user_ver = user_version()
        self.system_ver = system_version()

    def _show_welcome(self):
        self.busy = False
        self._refresh_versions()
        self.w_kicker.setText("УСТАНОВКА")
        self.w_title.setText("Куда поставить Bimoid")
        self.w_lead.setText(
            f"Сейчас мастер запущен учётной записью {self.login_name}. "
            f"Пакет {self.package} можно записать только ей или всем, кто входит на этот компьютер."
        )
        if self.user_ver:
            self.chip_user.setText(f"  У {self.login_name}: {self.user_ver}  ")
            self.chip_user.show()
        else:
            self.chip_user.hide()
        if self.system_ver:
            self.chip_all.setText(f"  Для всех: {self.system_ver}  ")
            self.chip_all.show()
        else:
            self.chip_all.hide()
        self.stack.setCurrentIndex(0)
        self._footer(primary=True)
        current = "system" if self.choice_all._on else "user"
        self._pick(current)

    def _chosen(self) -> str:
        return "system" if self.choice_all._on else "user"

    def _pick(self, key: str):
        self.choice_user.set_on(key == "user")
        self.choice_all.set_on(key == "system")
        if self.stack.currentIndex() != 0:
            return
        installed = self.system_ver if key == "system" else self.user_ver
        self.btn_primary.setText("Обновить" if installed else "Установить")
        self.btn_remove.setVisible(bool(installed))

    def _footer(self, back=False, remove=False, primary=False, retry=False, finish=False):
        self.btn_back.setVisible(back)
        self.btn_remove.setVisible(remove)
        self.btn_primary.setVisible(primary)
        self.btn_retry.setVisible(retry)
        self.btn_finish.setVisible(finish)

    def _on_primary(self):
        if self.stack.currentIndex() == 2 and self.scope == "system" and self.pass_edit.isVisible():
            self._submit_password()
            return
        if self.stack.currentIndex() == 1 or self.stack.currentIndex() == 2:
            self._run_page()
            return
        self.action = "install"
        self.scope = self._chosen()
        self._run_page()

    def _ask_remove_selected(self):
        self._ask_remove(self._chosen())

    def _ask_remove(self, scope: str):
        self.action = "remove"
        self.scope = scope
        if scope == "user":
            self.c_title.setText(f"Удалить у {self.login_name}?")
            self.c_lead.setText(
                "Файлы и ярлыки этой учётной записи будут убраны. Переписка сохранится в её домашней папке."
            )
            self.btn_primary.setText("Удалить")
        else:
            self.c_title.setText("Удалить у всех?")
            self.c_lead.setText(
                f"Программа исчезнет из общих папок компьютера. "
                "Для этого выберите учётную запись с правами и введите её пароль. "
                "Переписка каждого останется в его домашней папке."
            )
            self.btn_primary.setText("Удалить")
        self.stack.setCurrentIndex(1)
        self._footer(back=True, primary=True)

    def _run_page(self):
        system = self.scope == "system"
        remove = self.action == "remove"
        self.p_kicker.setText("УДАЛЕНИЕ" if remove else "УСТАНОВКА")
        self.p_kicker.setStyleSheet(f"color: {DANGER};" if remove else "")
        if system:
            self.p_title.setText("Права для всех пользователей")
            self.p_lead.setText(
                "Выберите учётную запись, которой разрешено ставить программы, и введите её пароль."
            )
            self.account_box.clear()
            accounts = admin_accounts()
            self.account_box.addItems(accounts)
            if self.login_name in accounts:
                self.account_box.setCurrentText(self.login_name)
            elif "user" in accounts:
                self.account_box.setCurrentText("user")
            self.account_label.show()
            self.account_box.show()
            self.pass_edit.clear()
            self.pass_edit.show()
            self.bar.hide()
            self.detail.clear()
            self.stack.setCurrentIndex(2)
            self.btn_primary.setText("Продолжить")
            self._footer(back=True, primary=True)
            self.pass_edit.setFocus()
            return
        who = f"учётной записи {self.login_name}"
        self.account_label.hide()
        self.account_box.hide()
        self.p_title.setText("Удаление" if remove else "Запись файлов")
        self.p_lead.setText(f"Записываю в домашнюю папку {who}." if not remove else f"Убираю файлы {who}.")
        self.pass_edit.hide()
        self.bar.show()
        self.bar.setRange(0, 0)
        self.detail.clear()
        self.stack.setCurrentIndex(2)
        self._footer()
        QTimer.singleShot(200, self._work)

    def _submit_password(self):
        secret = self.pass_edit.text()
        self.pass_edit.clear()
        if not secret:
            self.detail.setText("Введите пароль.")
            return
        self.pass_edit.hide()
        self.bar.show()
        self.bar.setRange(0, 0)
        self.detail.clear()
        self.p_lead.setText("Записываю в общие папки компьютера.")
        self._footer()
        self.busy = True
        self._start_sudo(secret)
        secret = ""

    def _retry(self):
        self.busy = False
        self._run_page()

    def _work(self):
        if self.busy:
            return
        self.busy = True
        try:
            if self.action == "remove":
                self._remove_user()
            else:
                self._install_user()
        except Exception as exc:
            self.busy = False
            self.bar.setRange(0, 1)
            self.bar.setValue(0)
            self.p_lead.setText("Запись в домашнюю папку не выполнена.")
            self.detail.setText(str(exc)[-360:])
            self._footer(retry=True)
            return
        self.busy = False
        self._success()

    def _install_user(self):
        stage = Path(tempfile.mkdtemp(prefix="bimoid-unpack-"))
        try:
            payload = subprocess.check_output(["rpm2cpio", self.rpm])
            subprocess.run(["cpio", "-idm", "--quiet"], input=payload, cwd=stage, check=True)
            src = stage / "usr" / "lib" / "bimoid-gko"
            if not src.is_dir():
                raise RuntimeError("В пакете нет файлов программы")
            if USER_LIB.exists():
                shutil.rmtree(USER_LIB)
            shutil.copytree(src, USER_LIB)
            (USER_LIB / "VERSION").write_text(self.package + "\n", encoding="utf-8")
            icons = stage / "usr" / "share" / "icons" / "hicolor"
            icon_file = ""
            if icons.is_dir():
                for item in icons.rglob("*"):
                    if not item.is_file():
                        continue
                    dest = ICON_ROOT / item.relative_to(icons)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, dest)
                    if item.name == "bimoid-gko.png" and "256x256" in str(item):
                        icon_file = str(dest)
            if not icon_file:
                icon_file = "bimoid-gko"
            USER_BIN.parent.mkdir(parents=True, exist_ok=True)
            USER_BIN.write_text(
                "#!/usr/bin/python3\n"
                "import sys\n"
                f"sys.path.insert(0, {str(USER_LIB)!r})\n"
                "from bimoid_gko.app import main\n"
                "raise SystemExit(main())\n",
                encoding="utf-8",
            )
            USER_BIN.chmod(0o755)
            menu = _desktop_text(str(USER_BIN), icon_file, "Клиент Bimoid")
            USER_MENU.parent.mkdir(parents=True, exist_ok=True)
            USER_MENU.write_text(menu, encoding="utf-8")
            USER_MENU.chmod(0o755)
            USER_AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
            USER_AUTOSTART.write_text(
                _desktop_text(f"{USER_BIN} --autostart", icon_file, "Автозапуск клиента Bimoid"),
                encoding="utf-8",
            )
            desk = desktop_dir()
            if desk is not None:
                link = desk / "bimoid-gko.desktop"
                link.write_text(menu, encoding="utf-8")
                link.chmod(0o755)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def _remove_user(self):
        if USER_LIB.exists():
            shutil.rmtree(USER_LIB)
        if USER_BIN.is_file():
            USER_BIN.unlink()
        if USER_MENU.is_file():
            USER_MENU.unlink()
        if USER_AUTOSTART.is_file():
            text = USER_AUTOSTART.read_text(encoding="utf-8", errors="replace")
            if ".local/bin/bimoid-gko" in text:
                USER_AUTOSTART.unlink()
        if ICON_ROOT.is_dir():
            for name in ("bimoid-gko.png", "bimoid-gko.svg", "bimoid-gko-yanao.svg"):
                for item in ICON_ROOT.rglob(name):
                    if item.is_file():
                        item.unlink()
        clear_shortcuts(HOME)

    def _start_sudo(self, secret: str):
        account = self.account_box.currentText().strip() or self.login_name
        self.admin_account = account
        if self.action == "remove":
            script = Path(tempfile.gettempdir()) / "bimoid-clear-shortcuts.py"
            script.write_text(
                "from pathlib import Path\n"
                "def clear(home):\n"
                "    desks = []\n"
                "    dirs = home / '.config' / 'user-dirs.dirs'\n"
                "    if dirs.is_file():\n"
                "        for line in dirs.read_text(encoding='utf-8', errors='replace').splitlines():\n"
                "            if line.startswith('XDG_DESKTOP_DIR=\"'):\n"
                "                raw = line.split('\"', 2)[1].replace('$HOME', str(home))\n"
                "                desks.append(Path(raw))\n"
                "    desks.extend((home / 'Рабочий стол', home / 'Desktop',\n"
                "                  home / '.local' / 'share' / 'applications',\n"
                "                  home / '.config' / 'autostart'))\n"
                "    seen = set()\n"
                "    for folder in desks:\n"
                "        if str(folder) in seen:\n"
                "            continue\n"
                "        seen.add(str(folder))\n"
                "        link = folder / 'bimoid-gko.desktop'\n"
                "        if link.is_file():\n"
                "            link.unlink()\n"
                "    marker = home / '.config' / 'bimoid-gko' / 'desktop-shortcut'\n"
                "    if marker.is_file():\n"
                "        marker.unlink()\n"
                "for home in Path('/home').iterdir():\n"
                "    if not home.is_dir():\n"
                "        continue\n"
                "    try:\n"
                "        uid = home.stat().st_uid\n"
                "    except OSError:\n"
                "        continue\n"
                "    if uid >= 1000:\n"
                "        clear(home)\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            # Скрипт пакета при удалении старый и пропускает доменные столы.
            args = [
                "sh", "-c",
                f"python3 {script}; rpm -e bimoid-gko; code=$?; "
                "rpm -q bimoid-gko >/dev/null 2>&1 || code=0; "
                f"rm -f {script}; exit $code",
            ]
        else:
            # Без сети ставим локальный пакет, если все зависимости уже есть.
            # При нехватке пакетов DNF сам разрешит зависимости.
            args = [
                "sh", "-c",
                'if rpm -U --replacepkgs --test "$1" >/dev/null 2>&1; then '
                'exec rpm -Uvh --replacepkgs "$1"; '
                'else exec dnf -y install "$1"; fi',
                "bimoid-install", self.rpm,
            ]
        self.proc = None
        self.job = SudoJob(account, secret, args)
        self.job.done.connect(self._sudo_finished)
        self.job.start()

    def _sudo_finished(self, code: int, out=""):
        if not isinstance(out, str):
            out = ""
        out = out.strip()
        self.busy = False
        if code == 0:
            self._success()
            return
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        low = out.lower()
        who = getattr(self, "admin_account", self.login_name)
        if code == 124:
            self.p_lead.setText("Учётка не ответила. Выберите её снова и повторите.")
            self.detail.clear()
            self._footer(retry=True)
            return
        if "sudoers" in low or "не числится" in low:
            self.p_lead.setText(
                f"У {who} нет прав ставить программы всем. "
                "Выберите другую учётную запись или запишите Bimoid только себе."
            )
            self.detail.clear()
            self.btn_primary.setText("Только мне")
            self.scope = "user"
            self.action = "install"
            self.choice_user.set_on(True)
            self.choice_all.set_on(False)
            self._footer(primary=True)
            return
        if "sorry" in low or "попробуйте" in low or "парол" in low or "try again" in low:
            self.p_lead.setText("Пароль не подошёл.")
            self.detail.clear()
        else:
            self.p_lead.setText("Общая установка не выполнена.")
            self.detail.setText(out[-360:] if out else f"Код {code}")
        self._footer(retry=True)

    def _success(self):
        self.bar.show()
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.pass_edit.hide()
        self.account_label.hide()
        self.account_box.hide()
        self._refresh_versions()
        if self.action == "remove" and self.scope == "user":
            self.d_title.setText(f"Удалено у {self.login_name}")
            self.d_lead.setText("Ярлыки этой учётной записи убраны. Переписка на месте.")
            self.launch.hide()
        elif self.action == "remove":
            self.d_title.setText("Удалено у всех")
            self.d_lead.setText("Общая копия убрана. Переписка на компьютерах пользователей сохранена.")
            self.launch.hide()
        elif self.scope == "user":
            self.d_title.setText(f"Поставлено для {self.login_name}")
            self.d_lead.setText(
                "Ярлык лежит на рабочем столе этой учётной записи. "
                "Если Bimoid уже открыт, закройте значок у часов и запустите программу снова."
            )
            self.launch.show()
            self.launch.setChecked(True)
        else:
            self.d_title.setText("Поставлено для всех")
            self.d_lead.setText(
                "Программа доступна каждой учётной записи этого компьютера. "
                "Если Bimoid уже открыт, закройте значок у часов и запустите программу снова."
            )
            self.launch.show()
            self.launch.setChecked(True)
        self.stack.setCurrentIndex(3)
        self._footer(finish=True)

    def _finish(self):
        if self.action == "install" and self.launch.isChecked():
            binary = USER_BIN if self.scope == "user" and USER_BIN.is_file() else Path("/usr/bin/bimoid-gko")
            if binary.is_file():
                QProcess.startDetached(str(binary), [])
        self.accept()

    def reject(self):
        if self.busy:
            return
        super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        super().closeEvent(event)


def main() -> int:
    if len(sys.argv) < 2 or not Path(sys.argv[1]).is_file():
        app = QApplication(sys.argv)
        apply_light(app)
        QMessageBox.critical(None, "Bimoid", "В пакете нет файла программы.")
        return 1
    app = QApplication(sys.argv)
    apply_light(app)
    win = Installer(sys.argv[1])
    if os.environ.get("BIMOID_SETUP_TEST") == "1":
        win.show()
        if os.environ.get("BIMOID_SETUP_DONE") == "1":
            win.stack.setCurrentIndex(3)
            win.d_lead.setText("Bimoid записан для этой учётной записи.")
            win._footer(finish=True)

        def _shot():
            win.grab().save("/tmp/bimoid-setup-preview.png")
            app.quit()

        QTimer.singleShot(400, _shot)
        app.exec_()
        print("SETUP UI OK", win.login_name, win.package, "user", win.user_ver or "-", "system", win.system_ver or "-", flush=True)
        return 0
    return 0 if win.exec_() else 0


if __name__ == "__main__":
    sys.exit(main())
