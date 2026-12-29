"""Общие элементы интерфейса: аватары, значки, всплывающие уведомления."""

from __future__ import annotations

import html
import re
from datetime import date, datetime
from pathlib import Path

from PyQt5.QtCore import QByteArray, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from bimoid_gko import __author__, __city__, __org__, __site__, store, theme

PALETTE = ("#2F7BE5", "#7A5AF8", "#12A594", "#E5484D", "#F76B15", "#3E9B4F", "#AB4ABA", "#0090FF", "#D6409F", "#5B5BD6")


class SiteCredit(QLabel):
    """«Slayer · Ноябрьск» открывает сайт. Сам адрес в подписи не пишется."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.setTextFormat(Qt.RichText)
        self.refresh()

    def refresh(self) -> None:
        self.setText(
            '<div align="center" style="color:%s; font-size:8.5pt;">'
            '<a href="%s" style="color:%s; text-decoration:none;">%s · %s</a>'
            ' · %s</div>'
            % (
                theme.MUTED,
                __site__,
                theme.MUTED,
                html.escape(__author__),
                html.escape(__city__),
                html.escape(__org__),
            )
        )
        self.setOpenExternalLinks(True)


_avatar_cache: dict[tuple, QPixmap] = {}
URL_RE = re.compile(r"(https?://[^\s<>\"']+|www\.[^\s<>\"']+)", re.IGNORECASE)


def color_for(account: str) -> str:
    return PALETTE[sum(map(ord, account.lower())) % len(PALETTE)]


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s._@-]+", name.strip()) if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:1].upper()
    return (parts[0][:1] + parts[1][:1]).upper()


def clear_avatars() -> None:
    _avatar_cache.clear()


def avatar(name: str, account: str, size: int, status: int | None = None, avatar_path: str | Path | None = None) -> QPixmap:
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1.0
    img_path = Path(avatar_path) if avatar_path else store.get_account_avatar_path(account)
    path_str = str(img_path) if img_path and img_path.is_file() else ""
    mtime = img_path.stat().st_mtime if path_str else 0
    key = (name, account, size, status, ratio, path_str, mtime)
    pm = _avatar_cache.get(key)
    if pm is not None:
        return pm
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)

    drawn_photo = False
    if path_str:
        src = QPixmap(path_str)
        if not src.isNull():
            clip = QPainterPath()
            clip.addEllipse(0, 0, size, size)
            p.save()
            p.setClipPath(clip)
            sw, sh = src.width(), src.height()
            if sw > 0 and sh > 0:
                side = min(sw, sh)
                x_crop = (sw - side) // 2
                y_crop = (sh - side) // 2
                cropped = src.copy(x_crop, y_crop, side, side)
                p.drawPixmap(QRect(0, 0, size, size), cropped)
                drawn_photo = True
            p.restore()

    if not drawn_photo:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color_for(account)))
        p.drawEllipse(QRectF(0, 0, size, size))
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(9, int(size * 0.38)))
        p.setFont(font)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, initials(name))

    if status is not None:
        dot = max(9, int(size * 0.28))
        rect = QRectF(size - dot, size - dot, dot, dot)
        p.setBrush(QColor(theme.status_color(status)))
        pen = p.pen()
        pen.setColor(QColor(getattr(theme, "BG", "#FFFFFF") or "#FFFFFF"))
        pen.setWidthF(max(1.5, size / 22))
        p.setPen(pen)
        p.drawEllipse(rect.adjusted(1, 1, -1, -1))
    p.end()
    if len(_avatar_cache) > 600:
        _avatar_cache.clear()
    _avatar_cache[key] = pm
    return pm


def message_checks(delivered: bool, color: str = "#D6E6FB") -> QPixmap:
    """Одна или две галочки, вторая наложена на первую, как в Telegram."""
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1.0
    ratio = max(1.0, float(ratio))
    shift = 5.5
    width = 11.5 + (shift if delivered else 0)
    height = 12
    pm = QPixmap(int(width * ratio) + 2, int(height * ratio) + 2)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def tick(dx: float) -> None:
        painter.drawPolyline(QPolygonF([
            QPointF(dx + 0.8, 6.4),
            QPointF(dx + 3.7, 9.6),
            QPointF(dx + 9.6, 2.6),
        ]))

    tick(0)
    if delivered:
        tick(shift)
    painter.end()
    return pm


ICON_REPLIES = (
    '<path d="M6 4h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H9l-5 3v-4a3 3 0 0 1-1-2V7a3 3 0 0 1 3-3Z"/>'
    '<path d="M7 9h10M7 13h6"/>'
)
ICON_CLIP = (
    '<path d="M21.44 11.05 12.25 20.24a6 6 0 0 1-8.49-8.49l8.57-8.57'
    'A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>'
)
ICON_SHOT = (
    '<path d="M3 7V5a2 2 0 0 1 2-2h2"/>'
    '<path d="M17 3h2a2 2 0 0 1 2 2v2"/>'
    '<path d="M21 17v2a2 2 0 0 1-2 2h-2"/>'
    '<path d="M7 21H5a2 2 0 0 1-2-2v-2"/>'
)
ICON_SMILE = (
    '<circle cx="12" cy="12" r="8.6"/>'
    '<path d="M8.2 14.1a4.2 4.2 0 0 0 7.6 0"/>'
    '<circle cx="9" cy="10" r="1.05" fill="{color}" stroke="none"/>'
    '<circle cx="15" cy="10" r="1.05" fill="{color}" stroke="none"/>'
)
_ICON_CACHE: dict = {}


def stroke_icon(body: str, size: int = 22, color: str = "#6B7A88") -> QIcon:
    """Тонкий контурный значок, как у скрепки в Telegram."""
    app = QApplication.instance()
    ratio = max(1.0, float(app.devicePixelRatio())) if app is not None else 1.0
    key = (body, size, color, round(ratio, 2))
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    picture = QPixmap(max(1, int(size * ratio)), max(1, int(size * ratio)))
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.transparent)
    if renderer.isValid():
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter)
        painter.end()
    icon = QIcon(picture)
    _ICON_CACHE[key] = icon
    return icon


def status_dot(status: int, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.status_color(status)))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


_SVG = Path(__file__).resolve().parent / "gko-logo.svg"


def _paint_svg(target: QPixmap, source: Path, box: QRectF = None) -> bool:
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        return False
    painter = QPainter(target)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    if box is None:
        renderer.render(painter)
    else:
        renderer.render(painter, box)
    painter.end()
    return True


def wordmark(width: int = 400) -> QPixmap:
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1.0
    ratio = max(1.0, float(ratio))
    height = max(1, int(width * 182 / 567))
    pm = QPixmap(int(width * ratio), int(height * ratio))
    pm.fill(Qt.transparent)
    if not _paint_svg(pm, _SVG):
        return _bubble(64, 0, theme.BRAND)
    pm.setDevicePixelRatio(ratio)
    return pm


ICON_KINDS = ("bubble", "plane", "lines", "double", "pin")
ICON_TITLES = {
    "bubble": "Сообщение",
    "plane": "Самолёт",
    "lines": "Строки",
    "double": "Диалог",
    "pin": "Метка",
}
ICON = "bubble"


def use_icon(kind: str) -> None:
    global ICON
    ICON = kind if kind in ICON_KINDS else "bubble"


def _icon_painter(kind: str):
    return {"plane": _plane, "lines": _lines, "double": _double, "pin": _pin}.get(kind, _bubble)


def preview(kind: str, size: int = 48) -> QPixmap:
    return _icon_painter(kind)(size, 0, theme.BRAND)


def app_pixmap(size: int = 64, badge: int = 0, online: bool = True) -> QPixmap:
    return _icon_painter(ICON)(size, badge, theme.BRAND if online else "#8E9BA8")


def _bubble(size: int, badge: int, color: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64.0
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(0, 0, size, size), 14 * s, 14 * s)
    path = QPainterPath()
    path.addRoundedRect(QRectF(13 * s, 15 * s, 38 * s, 26 * s), 7 * s, 7 * s)
    tail = QPainterPath()
    tail.moveTo(20 * s, 40 * s)
    tail.lineTo(20 * s, 51 * s)
    tail.lineTo(32 * s, 40 * s)
    tail.closeSubpath()
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(path.united(tail))
    p.setBrush(QColor(color))
    for x in (24, 32, 40):
        p.drawEllipse(QRectF((x - 2.6) * s, 25.4 * s, 5.2 * s, 5.2 * s))
    _badge(p, size, badge)
    p.end()
    return pm


def _tile(p: QPainter, size: int, color: str) -> float:
    s = size / 64.0
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(0, 0, size, size), 14 * s, 14 * s)
    return s


def _plane(size: int, badge: int, color: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = _tile(p, size, color)
    p.setBrush(QColor("#FFFFFF"))
    path = QPainterPath()
    path.moveTo(16 * s, 34 * s)
    path.lineTo(48 * s, 16 * s)
    path.lineTo(40 * s, 48 * s)
    path.lineTo(32 * s, 36 * s)
    path.closeSubpath()
    p.drawPath(path)
    _badge(p, size, badge)
    p.end()
    return pm


def _lines(size: int, badge: int, color: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = _tile(p, size, color)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(14 * s, 16 * s, 36 * s, 28 * s), 8 * s, 8 * s)
    p.setBrush(QColor(color))
    for y in (24, 30, 36):
        p.drawRoundedRect(QRectF(20 * s, y * s, 24 * s, 3.2 * s), 1.6 * s, 1.6 * s)
    _badge(p, size, badge)
    p.end()
    return pm


def _double(size: int, badge: int, color: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = _tile(p, size, color)
    p.setBrush(QColor("#D6E0FF"))
    p.drawRoundedRect(QRectF(18 * s, 14 * s, 30 * s, 20 * s), 6 * s, 6 * s)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(14 * s, 26 * s, 32 * s, 20 * s), 6 * s, 6 * s)
    _badge(p, size, badge)
    p.end()
    return pm


def _pin(size: int, badge: int, color: str) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = _tile(p, size, color)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(22 * s, 16 * s, 20 * s, 20 * s))
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(28 * s, 22 * s, 8 * s, 8 * s))
    path = QPainterPath()
    path.moveTo(26 * s, 34 * s)
    path.lineTo(38 * s, 34 * s)
    path.lineTo(32 * s, 48 * s)
    path.closeSubpath()
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(path)
    _badge(p, size, badge)
    p.end()
    return pm


def _badge(p: QPainter, size: int, badge: int) -> None:
    if not badge:
        return
    s = size / 64.0
    text = str(badge) if badge < 100 else "99+"
    bw = max(26, 12 + 9 * len(text)) * s
    rect = QRectF(size - bw, 0, bw, 26 * s)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.DANGER))
    p.drawRoundedRect(rect, 13 * s, 13 * s)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(max(8, int(17 * s)))
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(rect, Qt.AlignCenter, text)


def app_icon(badge: int = 0, online: bool = True) -> QIcon:
    icon = QIcon()
    for size in (16, 22, 24, 32, 48, 64, 128):
        icon.addPixmap(app_pixmap(size, badge, online))
    return icon


def tray_icon(green: bool) -> QIcon:
    color = "#00B653" if green else theme.BRAND
    icon = QIcon()
    for size in (16, 22, 24, 32, 48, 64):
        icon.addPixmap(_icon_painter(ICON)(size, 0, color))
    return icon


def short_time(ts: float) -> str:
    moment = datetime.fromtimestamp(int(ts))
    today = date.today()
    if moment.date() == today:
        return moment.strftime("%H:%M")
    if (today - moment.date()).days < 7:
        return ("пн", "вт", "ср", "чт", "пт", "сб", "вс")[moment.weekday()]
    return moment.strftime("%d.%m.%y")


MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")


def day_title(ts: float) -> str:
    day = datetime.fromtimestamp(int(ts)).date()
    delta = (date.today() - day).days
    if delta == 0:
        return "Сегодня"
    if delta == 1:
        return "Вчера"
    text = f"{day.day} {MONTHS[day.month - 1]}"
    if day.year != date.today().year:
        text += f" {day.year}"
    return text


class Toast(QFrame):
    clicked = pyqtSignal(object)
    closed = pyqtSignal(object)

    def __init__(self, key, title: str, text: str, pixmap: QPixmap, persistent: bool):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.key = key
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("toast")
        self.setStyleSheet(
            f"QFrame#toast QLabel {{ background: transparent; color: {theme.TEXT}; }}"
        )
        self.setFixedWidth(380)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)
        pic = QLabel()
        pic.setPixmap(pixmap)
        pic.setFixedSize(40, 40)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        name = QLabel()
        name.setTextFormat(Qt.PlainText)
        name.setStyleSheet("font-weight: 600;")
        self.name_label = name
        self.picture = pic
        app = QLabel("Bimoid")
        app.setStyleSheet(f"color: {theme.ACCENT}; font-size: 12px;")
        dismiss = QToolButton()
        dismiss.setText("×")
        dismiss.setToolTip("Закрыть без прочтения")
        dismiss.setFixedSize(26, 26)
        dismiss.setStyleSheet(f"QToolButton {{ padding: 0; border: none; color: {theme.MUTED}; font-size: 20px; }}"
                              f"QToolButton:hover {{ background: {theme.HOVER}; border-radius: 6px; }}")
        dismiss.clicked.connect(self.close)
        head.addWidget(name, 1)
        head.addWidget(app)
        head.addWidget(dismiss)
        body = self.body = QLabel()
        body.setTextFormat(Qt.PlainText)
        body.setWordWrap(True)
        body.setMaximumHeight(body.fontMetrics().lineSpacing() * 3 + 6)
        col.addLayout(head)
        col.addWidget(body)
        lay.addWidget(pic, 0, Qt.AlignTop)
        lay.addLayout(col, 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close)
        self.update_message(title, text, pixmap, persistent)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(theme.ACCENT), 2))
        painter.setBrush(QColor(theme.SURFACE))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Обрезаем фон и на рабочих столах без композитного менеджера.
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 12, 12)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def update_message(self, title, text, pixmap, persistent):
        self.picture.setPixmap(pixmap)
        title = " ".join(title.split())
        self.name_label.setText(self.name_label.fontMetrics().elidedText(title, Qt.ElideRight, 168))
        text = " ".join(text[:512].split())
        self.body.setText(self.body.fontMetrics().elidedText(text, Qt.ElideRight, 540))
        self.persistent = persistent
        self.timer.stop()
        if not persistent and not self.underMouse():
            self.timer.start(7000)
        self.layout().activate()
        self.update()

    def enterEvent(self, event):
        self.timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.persistent:
            self.timer.start(3000)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
        self.close()

    def closeEvent(self, event):
        self.closed.emit(self)
        super().closeEvent(event)


class ToastManager:
    def __init__(self, on_click):
        self.on_click = on_click
        self.toasts: list[Toast] = []

    def show(self, key, title: str, text: str, pixmap: QPixmap, persistent=False, typing=False) -> None:
        self.close_for(key, typing_only=True)
        toast = Toast(key, title, text, pixmap, persistent)
        toast.typing = typing
        toast.clicked.connect(self.on_click)
        toast.closed.connect(self._closed)
        self.toasts.append(toast)
        if not persistent:
            for old in self.toasts[:-4]:
                if not old.persistent:
                    old.close()
        self._layout()
        toast.raise_()

    def close_for(self, key, typing_only=False) -> None:
        for toast in list(self.toasts):
            if (key is None or toast.key == key) and (not typing_only or toast.typing):
                toast.close()

    def _closed(self, toast) -> None:
        if toast in self.toasts:
            self.toasts.remove(toast)
        self._layout()

    def _layout(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area: QRect = screen.availableGeometry()
        y = area.bottom() - 16
        for index, toast in enumerate(reversed(self.toasts)):
            toast.adjustSize()
            y -= toast.height()
            if index >= 4 or y < area.top():
                toast.hide()
                continue
            toast.move(QPoint(area.right() - toast.width() - 16, y))
            toast.show()
            y -= 10
