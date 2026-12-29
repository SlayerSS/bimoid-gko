"""Окно переписки: вкладки собеседников, лента сообщений, поле ввода."""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QByteArray, QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRegion,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
    QTextOption,
)
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QTabBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from bimoid_gko import emoji, files, theme
from bimoid_gko.widgets import ICON_CLIP, ICON_REPLIES, ICON_SHOT, ICON_SMILE, app_icon, avatar, day_title, message_checks, status_dot, stroke_icon

GROUP_GAP = 300
BUBBLE_MAX = 440


def _fade(widget, duration=160):
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)

    def finish():
        widget.setGraphicsEffect(None)

    anim.finished.connect(finish)
    anim.start()
    widget._fade_anim = anim


def _rise(widget):
    widget.adjustSize()
    height = max(widget.sizeHint().height(), 28)
    widget.setMaximumHeight(6)
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    grow = QPropertyAnimation(widget, b"maximumHeight", widget)
    grow.setDuration(200)
    grow.setStartValue(6)
    grow.setEndValue(height)
    grow.setEasingCurve(QEasingCurve.OutCubic)
    fade = QPropertyAnimation(effect, b"opacity", widget)
    fade.setDuration(180)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(QEasingCurve.OutCubic)

    def finish():
        widget.setMaximumHeight(16777215)
        widget.setGraphicsEffect(None)

    fade.finished.connect(finish)
    grow.start()
    fade.start()
    widget._rise_anim = (grow, fade)


class Composer(QTextEdit):
    """Поле ввода: смайл виден картинкой сразу, собеседнику уходит код Bimoid."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setPlaceholderText("Сообщение...")
        self.setAcceptRichText(True)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.document().documentLayout().documentSizeChanged.connect(self.fit)
        self.restyle()
        self.fit()

    def restyle(self):
        self.setStyleSheet(
            f"QTextEdit {{ background: transparent; color: {theme.TEXT}; border: none; padding: 6px 6px 6px 12px; }}"
        )

    def fit(self, *_):
        height = self.document().size().height()
        self.setFixedHeight(int(min(160, max(40, height + 8))))

    def message_text(self) -> str:
        parts: list[str] = []
        block = self.document().begin()
        first = True
        while block.isValid():
            if not first:
                parts.append("\n")
            first = False
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                fmt = frag.charFormat()
                if fmt.isImageFormat():
                    parts.append(emoji.code_from_name(fmt.toImageFormat().name()))
                else:
                    parts.append(frag.text().replace("\uFFFC", ""))
                it += 1
            block = block.next()
        return "".join(parts)

    def set_message(self, text: str):
        self.clear()
        cursor = self.textCursor()
        for kind, *rest in emoji.walk(text or ""):
            if kind == "smile":
                self._put_smile(cursor, rest[1])
            else:
                cursor.insertText(rest[0])
        self.setTextCursor(cursor)

    def insert_smile(self, code: str):
        cursor = self.textCursor()
        self._put_smile(cursor, emoji.file_for_code(code))
        self.setTextCursor(cursor)
        self.setFocus()

    def _put_smile(self, cursor, filename: str):
        path = emoji.path_for(filename) if filename and not self.page.app.cfg.get("text_emoji") else None
        if path is None or not path.is_file():
            cursor.insertText(emoji.code_for(filename) if filename else "")
            return
        url = QUrl(path.as_uri())
        self.document().addResource(QTextDocument.ImageResource, url, QImage(str(path)))
        fmt = QTextImageFormat()
        fmt.setName(url.toString())
        fmt.setWidth(18)
        fmt.setHeight(18)
        cursor.insertImage(fmt)

    def keyPressEvent(self, event):
        enter = event.key() in (Qt.Key_Return, Qt.Key_Enter)
        if not enter:
            self.last_enter = 0
        if enter:
            shift = bool(event.modifiers() & Qt.ShiftModifier)
            ctrl = bool(event.modifiers() & Qt.ControlModifier)
            if self.page.app.cfg.get("double_enter") and not shift and not ctrl:
                now = time.monotonic()
                if not event.isAutoRepeat() and now - getattr(self, "last_enter", 0) < .5:
                    self.last_enter = 0
                    self.page.send()
                    return
                self.last_enter = now
            elif self.page.app.cfg.get("enter_sends", False):
                if not shift:
                    self.page.send()
                    return
            elif ctrl:
                self.page.send()
                return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        paths = []
        if source.hasUrls():
            for url in source.urls():
                local = url.toLocalFile()
                if local and Path(local).is_file():
                    paths.append(Path(local))
        if paths:
            self.page.app.send_paths(self.page.key, paths)
            return
        super().insertFromMimeData(source)


def _smile_pixmap(path, size: int) -> QPixmap:
    source = QPixmap(str(path))
    if source.isNull():
        return source
    app = QApplication.instance()
    ratio = max(1.0, float(app.devicePixelRatio())) if app is not None else 1.0
    pixels = max(1, int(round(size * ratio)))
    if source.width() != pixels or source.height() != pixels:
        source = source.scaled(pixels, pixels, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    source.setDevicePixelRatio(ratio)
    return source


class SmileView(QWidget):
    """Один смайл с прозрачным фоном, без белой подложки."""

    def __init__(self, path, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAutoFillBackground(False)
        self.pix = _smile_pixmap(path, size)

    def paintEvent(self, event):
        if self.pix.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        ratio = self.pix.devicePixelRatio() or 1.0
        width = self.pix.width() / ratio
        height = self.pix.height() / ratio
        painter.drawPixmap(int((self.width() - width) / 2), int((self.height() - height) / 2), self.pix)


class Bubble(QWidget):
    def __init__(self, page, record: dict, compact: bool):
        super().__init__()
        self.page = page
        self.record = dict(record)
        self.raw = record.get("text", "")
        self.mine = bool(record.get("mine"))
        self.done = bool(record.get("delivered"))
        self.mark = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 1 if compact else 6, 18, 1)
        frame = QFrame()
        self.frame = frame
        frame.setObjectName("bubble")
        frame.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(13, 8, 13, 6)
        inner.setSpacing(2)
        text = QLabel()
        self.body = text
        text.setTextFormat(Qt.RichText)
        text.setWordWrap(True)
        text.setOpenExternalLinks(True)
        text.setTextInteractionFlags(Qt.TextBrowserInteraction)
        font = QFont(text.font())
        font.setPointSizeF(10.5)
        text.setFont(font)
        metrics = QFontMetrics(font)
        lines = record.get("text", "").splitlines() or [""]
        widest = max(metrics.horizontalAdvance(line) for line in lines)
        text.setMinimumWidth(min(BUBBLE_MAX, widest + 4))
        text.setMaximumWidth(BUBBLE_MAX)
        self.lone = QWidget()
        self.lone_lay = QHBoxLayout(self.lone)
        self.lone_lay.setContentsMargins(0, 0, 0, 0)
        self.lone_lay.setSpacing(4)
        self.lone.hide()
        meta = QHBoxLayout()
        meta.setSpacing(4)
        meta.addStretch(1)
        when = datetime.fromtimestamp(int(record.get("t", time.time()))).strftime("%H:%M")
        stamp = QLabel(when + ("  · офлайн" if record.get("offline") else ""))
        self.stamp = stamp
        meta.addWidget(stamp)
        if self.mine:
            self.mark = QLabel()
            meta.addWidget(self.mark, 0, Qt.AlignBottom)
        inner.addWidget(self.lone)
        inner.addWidget(text)
        inner.addLayout(meta)
        self.restyle()
        if self.mine:
            lay.addStretch(1)
            lay.addWidget(frame)
        else:
            lay.addWidget(frame)
            lay.addStretch(1)

    def restyle(self):
        mine = self.mine
        plain = self.page.app.cfg.get("text_emoji")
        alone = [] if plain else emoji.lone_files(self.raw)
        self._plain = bool(alone) and len(alone) <= 3
        if self._plain:
            self.frame.setStyleSheet(
                "QFrame#bubble { background: transparent; border: none; }"
                "QLabel { background: transparent; border: none; }"
            )
            self.frame.layout().setContentsMargins(0, 0, 0, 0)
        else:
            self.frame.setStyleSheet(
                "QFrame#bubble { background: %s; border: %s; border-radius: 16px; }"
                "QLabel { background: transparent; border: none; }"
                % (theme.MINE if mine else theme.THEIRS, "none" if mine else f"1px solid {theme.LINE}")
            )
            self.frame.layout().setContentsMargins(13, 8, 13, 6)
        link = "#FFFFFF" if mine else theme.ACCENT
        self.body.setStyleSheet(f"color: {'#FFFFFF' if mine else theme.TEXT};")
        if self._plain:
            self._show_alone(alone)
        else:
            self.lone.hide()
            self.body.show()
            metrics = QFontMetrics(self.body.font())
            lines = (self.raw or "").splitlines() or [""]
            widest = max(metrics.horizontalAdvance(line) for line in lines)
            self.body.setMinimumWidth(min(BUBBLE_MAX, widest + 4))
            html_text = emoji.render(self.raw, 16, smiles=not plain).replace("<a ", f'<a style="color:{link};" ')
            self.body.setText(html_text)
        if self._plain:
            self.stamp.setStyleSheet(f"color: {theme.MUTED}; font-size: 8pt; background: transparent;")
        else:
            self.stamp.setStyleSheet(f"color: {'#D6E6FB' if mine else theme.MUTED}; font-size: 8pt;")
        if self.mark is not None:
            self.mark.setPixmap(message_checks(self.done, "#8AA0B8" if self._plain else "#D6E6FB"))

    def _show_alone(self, files: list[str]):
        size = (72, 64, 56)[len(files) - 1]
        while self.lone_lay.count():
            item = self.lone_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for filename in files:
            path = emoji.path_for(filename)
            if not path.is_file():
                continue
            self.lone_lay.addWidget(SmileView(path, size))
        self.body.hide()
        self.body.setMinimumWidth(0)
        self.lone.show()

    def delivered(self):
        self.done = True
        self.record["delivered"] = True
        if self.mark is not None:
            self.mark.setPixmap(message_checks(True, "#8AA0B8" if self._plain else "#D6E6FB"))

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("Ответить", lambda: self.page.reply_to(self.raw))
        menu.addAction("Копировать", lambda: QApplication.clipboard().setText(self.raw))
        menu.addAction("Удалить у себя", lambda: self.page.delete_local(self))
        menu.exec_(event.globalPos())


_IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "bmp"}


def _image_path(record: dict) -> str:
    name = record.get("title") or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in _IMAGE_EXT:
        return ""
    for raw in record.get("paths") or []:
        path = Path(raw)
        if path.is_file() and path.suffix.lower().lstrip(".") in _IMAGE_EXT:
            return str(path)
    return ""


def _image_preview(path: str, max_w: int = 280, max_h: int = 320) -> QPixmap:
    source = QPixmap(path)
    if source.isNull():
        return source
    app = QApplication.instance()
    ratio = max(1.0, float(app.devicePixelRatio())) if app is not None else 1.0
    source.setDevicePixelRatio(1.0)
    fitted = source.scaled(int(max_w * ratio), int(max_h * ratio), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    fitted.setDevicePixelRatio(ratio)
    width = fitted.width() / ratio
    height = fitted.height() / ratio
    canvas = QPixmap(fitted.size())
    canvas.setDevicePixelRatio(ratio)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, width, height), 16, 16)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, fitted)
    painter.end()
    return canvas


def _file_meta(ext: str, pending: bool) -> tuple[str, str, str]:
    """Вид значка, цвет плашки и короткая подпись."""
    key = (ext or "").lower()
    short = (ext or "FILE")[:4].upper()
    if pending:
        return "file", "#8E9BA8", short
    kinds = (
        ("image", "#2F80ED", ("png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico", "tif", "tiff", "heic")),
        ("pdf", "#E24B4B", ("pdf",)),
        ("archive", "#E39B2B", ("zip", "rar", "7z", "tar", "gz", "bz2", "xz")),
        ("doc", "#3B6FD8", ("doc", "docx", "rtf", "odt")),
        ("text", "#5C6B7C", ("txt", "md", "log")),
        ("sheet", "#1F8A4C", ("xls", "xlsx", "csv", "ods")),
        ("slide", "#E07A2F", ("ppt", "pptx", "odp")),
        ("audio", "#9B59D0", ("mp3", "wav", "ogg", "flac", "aac", "m4a", "wma")),
        ("video", "#D4537E", ("mp4", "mov", "avi", "mkv", "webm", "wmv", "mpeg", "mpg")),
        ("code", "#2A9D8F", ("py", "js", "ts", "json", "xml", "html", "htm", "css", "sql", "sh")),
        ("app", "#6B5BD2", ("exe", "msi", "apk", "deb", "rpm", "dmg")),
    )
    for kind, color, names in kinds:
        if key in names:
            return kind, color, short
    return "file", "#5C6B7C", short


def _file_glyph(painter: QPainter, kind: str, left: float, top: float, right: float) -> None:
    if kind == "image":
        painter.drawEllipse(QPointF(right - 11, top + 7), 2.1, 2.1)
        painter.drawPolyline(QPolygonF([
            QPointF(left + 4, top + 16),
            QPointF(left + 10, top + 9),
            QPointF(left + 15, top + 14),
            QPointF(right - 7, top + 6),
            QPointF(right - 4, top + 16),
        ]))
    elif kind == "archive":
        y = top + 11
        painter.drawLine(QPointF(left + 4, y), QPointF(right - 4, y))
        painter.drawLine(QPointF((left + right) / 2, y - 3), QPointF((left + right) / 2, y + 3))
    elif kind in ("doc", "text"):
        width = right - left
        for index, y in enumerate((top + 7, top + 11.5, top + 16)):
            painter.drawLine(QPointF(left + 4, y), QPointF(left + width - (10 if index == 2 else 4), y))
    elif kind == "sheet":
        rect = QRectF(left + 4, top + 5, right - left - 8, 13)
        painter.drawRect(rect)
        painter.drawLine(QPointF(rect.left(), rect.top() + 6.5), QPointF(rect.right(), rect.top() + 6.5))
        painter.drawLine(QPointF(rect.left() + rect.width() / 2, rect.top()), QPointF(rect.left() + rect.width() / 2, rect.bottom()))
    elif kind == "slide":
        painter.drawRoundedRect(QRectF(left + 4, top + 5, right - left - 8, 13), 2, 2)
    elif kind == "audio":
        painter.drawEllipse(QPointF(left + 9, top + 15), 3.1, 2.3)
        painter.drawLine(QPointF(left + 12, top + 14.5), QPointF(left + 12, top + 5))
        painter.drawLine(QPointF(left + 12, top + 5), QPointF(left + 18, top + 7))
    elif kind == "video":
        painter.drawPolygon(QPolygonF([
            QPointF(left + 8, top + 6),
            QPointF(left + 8, top + 16),
            QPointF(right - 6, top + 11),
        ]))
    elif kind == "code":
        painter.drawPolyline(QPolygonF([
            QPointF(left + 10, top + 6),
            QPointF(left + 5, top + 11),
            QPointF(left + 10, top + 16),
        ]))
        painter.drawPolyline(QPolygonF([
            QPointF(right - 10, top + 6),
            QPointF(right - 5, top + 11),
            QPointF(right - 10, top + 16),
        ]))
    elif kind == "app":
        painter.drawRoundedRect(QRectF(left + 6, top + 5, 14, 14), 3, 3)
        painter.drawEllipse(QPointF(left + 13, top + 12), 2.2, 2.2)


def _file_title(name: str, metrics: QFontMetrics, width: int) -> str:
    if metrics.horizontalAdvance(name) <= width:
        return name
    if "." in name and not name.startswith("."):
        stem, ext = name.rsplit(".", 1)
        tail = "…" + ext
        tail_w = metrics.horizontalAdvance(tail)
        if tail_w < width:
            keep = stem
            while keep and metrics.horizontalAdvance(keep) + tail_w > width:
                keep = keep[:-1]
            return (keep or stem[:1]) + tail
    return metrics.elidedText(name, Qt.ElideMiddle, width)


class FileBubble(QWidget):
    """Карточка файла как в Telegram: значок с типом, имя, размер. Щелчок открывает."""

    def __init__(self, app, record: dict):
        super().__init__()
        self.app = app
        self.fid = record.get("fid") or ""
        self.record = dict(record)
        mine = bool(record.get("mine"))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 4, 18, 4)
        self.frame = QFrame()
        self.frame.setObjectName("filebubble")
        self.frame.setCursor(Qt.PointingHandCursor)
        self.frame.setFixedWidth(300)
        inner = QHBoxLayout(self.frame)
        inner.setContentsMargins(8, 8, 12, 8)
        inner.setSpacing(10)
        self.badge = QLabel()
        self.badge.setFixedSize(48, 48)
        self.badge.setAutoFillBackground(False)
        self.badge.setStyleSheet("background: transparent; border: none;")
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.title = QLabel()
        self.detail = QLabel()
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.bar.setFixedHeight(4)
        for widget in (self.title, self.detail, self.bar):
            widget.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text_col.addWidget(self.title)
        text_col.addWidget(self.detail)
        text_col.addWidget(self.bar)
        self.photo = QLabel()
        self.photo.setAutoFillBackground(False)
        self.photo.setStyleSheet("background: transparent; border: none;")
        self.photo.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.photo.hide()
        inner.addWidget(self.badge)
        inner.addWidget(self.photo)
        inner.addLayout(text_col, 1)
        self.frame.mouseReleaseEvent = self._click
        self.yes = QToolButton(self)
        self.no = QToolButton(self)
        for button, mark, color, tip in (
            (self.yes, "✓", "#2FB36B", "Принять"),
            (self.no, "✕", "#D64545", "Отклонить"),
        ):
            button.setText(mark)
            button.setToolTip(tip)
            button.setFixedSize(36, 36)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                f"QToolButton {{ background: {color}; color: white; border: none; border-radius: 18px; font-size: 14pt; font-weight: 700; }}"
            )
        self.yes.clicked.connect(lambda: self.app.accept_file(self.fid))
        self.no.clicked.connect(lambda: self.app.decline_file(self.fid))
        self.yes.hide()
        self.no.hide()
        if mine:
            lay.addStretch(1)
            lay.addWidget(self.frame)
        else:
            lay.addWidget(self.frame)
            lay.addWidget(self.yes)
            lay.addWidget(self.no)
            lay.addStretch(1)
        self.apply(record)

    def _badge(self, ext: str, mine: bool, phase: str, pending: bool = False):
        """Лист с загнутым углом, а не цветной квадрат."""
        app = QApplication.instance()
        ratio = max(1.0, float(app.devicePixelRatio())) if app is not None else 1.0
        side = 48
        pm = QPixmap(max(1, int(side * ratio)), max(1, int(side * ratio)))
        pm.setDevicePixelRatio(ratio)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        kind, color, label = _file_meta(ext, pending)
        accent = QColor(color)
        ink = QColor("#FFFFFF") if mine else accent
        left, top, right, bottom, fold, radius = 9, 5, 39, 43, 10, 3.2
        page = QPainterPath()
        page.moveTo(left + radius, top)
        page.lineTo(right - fold, top)
        page.lineTo(right, top + fold)
        page.lineTo(right, bottom - radius)
        page.quadTo(right, bottom, right - radius, bottom)
        page.lineTo(left + radius, bottom)
        page.quadTo(left, bottom, left, bottom - radius)
        page.lineTo(left, top + radius)
        page.quadTo(left, top, left + radius, top)
        page.closeSubpath()
        # На синем и на тёмном пузыре лист сплошной: фон не должен просвечивать.
        solid = mine or theme.THEIRS != "#FFFFFF"
        painter.setBrush(QColor("#FFFFFF") if solid else Qt.NoBrush)
        edge = QColor("#D7DEE6") if solid else ink
        painter.setPen(QPen(edge, 1.35 if solid else 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(page)
        painter.setBrush(Qt.NoBrush)
        painter.drawLine(QPointF(right - fold, top + 1), QPointF(right - fold, top + fold))
        painter.drawLine(QPointF(right - fold, top + fold), QPointF(right - 1, top + fold))
        painter.setPen(QPen(accent if solid else ink, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        _file_glyph(painter, kind, left, top + fold - 2, right)
        painter.setClipPath(page)
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawRect(int(left), int(bottom - 14), int(right - left + 2), 16)
        painter.setClipping(False)
        label = label[:4]
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(6.2 if len(label) > 3 else 7.2)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(QRectF(left, bottom - 14, right - left, 14), Qt.AlignCenter, label)
        painter.end()
        self.badge.setPixmap(pm)

    def apply(self, record: dict):
        self.record = dict(record)
        self.fid = record.get("fid") or self.fid
        mine = bool(record.get("mine"))
        phase = record.get("phase") or ""
        pending = phase == "offer" and not mine
        name = record.get("title") or "Файл"
        ext = ""
        if "." in name and not name.startswith("."):
            ext = name.rsplit(".", 1)[-1][:4].upper()
        preview = _image_preview(_image_path(record)) if not pending else QPixmap()
        self._photo_mode = not preview.isNull()
        if self._photo_mode:
            self._show_photo(preview)
        else:
            if pending:
                bubble_bg, bubble_border = ("#343A42", theme.LINE) if theme.BG == "#1A1D21" else ("#E6E9ED", theme.LINE)
            elif mine:
                bubble_bg, bubble_border = theme.MINE, "transparent"
            else:
                bubble_bg, bubble_border = theme.THEIRS, theme.LINE
            self.frame.setStyleSheet(
                "QFrame#filebubble { background: %s; border: 1px solid %s; border-radius: 14px; }"
                "QLabel { background: transparent; border: none; }"
                % (bubble_bg, bubble_border)
            )
            self.frame.setFixedWidth(300)
            self.frame.layout().setContentsMargins(8, 8, 12, 8)
            self._show_file()
            self._badge(ext, mine, phase, pending)
        if pending:
            ink, muted = theme.TEXT, theme.MUTED
        else:
            ink = "#FFFFFF" if mine else theme.TEXT
            muted = "#D6E6FB" if mine else theme.MUTED
        self.title.setStyleSheet(f"font-weight: 600; color: {ink}; background: transparent;")
        self.detail.setStyleSheet(f"color: {muted}; font-size: 8.5pt; background: transparent;")
        metrics = QFontMetrics(self.title.font())
        self.title.setText(_file_title(name, metrics, 210))
        size = int(record.get("size") or 0)
        size_text = files.human_size(size) if size else ""
        paths = [path for path in (record.get("paths") or []) if path]
        if phase == "offer":
            line = "Нажмите, чтобы принять"
        elif phase in ("wait", "progress"):
            line = record.get("detail") or "Передача…"
        elif phase == "declined":
            line = "Отклонён"
        elif phase == "error":
            line = record.get("detail") or "Не удалось"
        else:
            line = size_text or ("Открыть" if paths else "Файл")
        if size_text and phase in ("offer", "wait", "progress", "done", ""):
            if phase in ("wait", "progress") and record.get("detail"):
                line = record.get("detail")
            elif phase not in ("offer", "error", "declined"):
                line = size_text
        self.detail.setText(line)
        tip = paths[0] if len(paths) == 1 else (paths[0] if paths else name)
        self.title.setToolTip(name)
        self.detail.setToolTip(str(tip))
        self.bar.setVisible(phase == "progress" and not self._photo_mode)
        self.bar.setValue(max(0, min(100, int(record.get("ratio") or 0))))
        self.yes.setVisible(pending)
        self.no.setVisible(pending)

    def _show_photo(self, preview: QPixmap):
        ratio = preview.devicePixelRatio() or 1.0
        self.frame.setStyleSheet("QFrame#filebubble { background: transparent; border: none; } QLabel { background: transparent; border: none; }")
        self.frame.setFixedWidth(max(48, int(preview.width() / ratio)))
        self.frame.layout().setContentsMargins(0, 0, 0, 0)
        self.frame.layout().setStretch(2, 0)
        self.badge.hide()
        self.title.hide()
        self.detail.hide()
        self.photo.setPixmap(preview)
        self.photo.show()

    def _show_file(self):
        self.frame.layout().setStretch(2, 1)
        self.photo.hide()
        self.photo.clear()
        self.badge.show()
        self.title.show()
        self.detail.show()

    def _click(self, event):
        if event.button() == Qt.LeftButton:
            self.app.activate_file(self.fid)
        elif event.button() == Qt.RightButton:
            self.app.file_menu(self.fid, event.globalPos())


class EmojiBox(QWidget):
    """Панель смайлов над кнопкой. Углы окна прозрачные, картинки без подложки."""

    PAD = (8, 8, 8, 14)

    def __init__(self, composer):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.composer = composer
        composer.destroyed.connect(self.close)
        self.setFixedSize(376, 304)
        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(84, 84)
        self.preview.setAutoFillBackground(False)
        self.preview.setStyleSheet(
            f"QLabel {{ background: {theme.SURFACE}; border: 1px solid {theme.LINE}; border-radius: 20px; }}"
        )
        mask = QPainterPath()
        mask.addRoundedRect(0, 0, 84, 84, 20, 20)
        self.preview.setMask(QRegion(mask.toFillPolygon().toPolygon()))
        self.preview.hide()
        self._preview_hide = QTimer(self)
        self._preview_hide.setSingleShot(True)
        self._preview_hide.setInterval(70)
        self._preview_hide.timeout.connect(self.preview.hide)
        left, top, right, bottom = self.PAD
        root = QVBoxLayout(self)
        root.setContentsMargins(left + 6, top + 6, right + 6, bottom + 6)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        items = emoji.picker()
        recent = [item for item in (composer.page.app.cfg.get("recent_emoji") or []) if isinstance(item, str)]
        known = {code: filename for filename, code in items}
        ordered = [(known[code], code) for code in recent if code in known]
        seen = {code for _filename, code in ordered}
        ordered.extend((filename, code) for filename, code in items if code not in seen)
        for n, (filename, code) in enumerate(ordered):
            button = QToolButton()
            button.setAutoRaise(True)
            button.setFixedSize(40, 40)
            button.setIconSize(QSize(28, 28))
            button.setToolTip(code)
            button.setStyleSheet(
                "QToolButton { background: transparent; border: none; border-radius: 8px; }"
                f"QToolButton:hover {{ background: {theme.HOVER}; }}"
            )
            picture = _smile_pixmap(emoji.path_for(filename), 28)
            if not picture.isNull():
                button.setIcon(QIcon(picture))
            else:
                button.setText(code)
            button.setProperty("file", filename)
            button.installEventFilter(self)
            button.clicked.connect(lambda _=False, c=code: self._pick(c))
            grid.addWidget(button, n // 8, n % 8)
        self.scroll.setWidget(body)
        root.addWidget(self.scroll, 1)

    def paintEvent(self, event):
        left, top, right, bottom = self.PAD
        card = self.rect().adjusted(left, top, -right, -bottom)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(16, 32, 48, 40))
        painter.drawRoundedRect(card.adjusted(0, 3, 0, 4), 18, 18)
        painter.setBrush(QColor(theme.SURFACE))
        painter.setPen(QPen(QColor(theme.LINE), 1))
        painter.drawRoundedRect(card, 16, 16)

    def _pick(self, code: str):
        self.composer.insert_smile(code)
        recent = [item for item in (self.composer.page.app.cfg.get("recent_emoji") or []) if item != code]
        recent.insert(0, code)
        self.composer.page.app.cfg["recent_emoji"] = recent[:24]
        self.composer.page.app.cfg.save()
        self.composer.setFocus()

    def eventFilter(self, obj, event):
        if isinstance(obj, QToolButton):
            if event.type() == QEvent.Enter:
                self._preview_hide.stop()
                self._show_preview(obj)
            elif event.type() == QEvent.Leave:
                self._preview_hide.start()
        return super().eventFilter(obj, event)

    def _show_preview(self, button):
        pix = _smile_pixmap(emoji.path_for(button.property("file") or ""), 64)
        if pix.isNull():
            return
        self.preview.setPixmap(pix)
        top = button.mapTo(self, QPoint(0, 0))
        x = top.x() + button.width() // 2 - self.preview.width() // 2
        y = top.y() - self.preview.height() - 6
        if y < self.PAD[1] + 4:
            y = top.y() + button.height() + 6
        x = max(self.PAD[0] + 4, min(x, self.width() - self.PAD[2] - self.preview.width() - 4))
        self.preview.move(x, y)
        self.preview.show()
        self.preview.raise_()

    def hideEvent(self, event):
        self.preview.hide()
        super().hideEvent(event)


class Divider(QWidget):
    def __init__(self, text: str, system: bool = False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10 if not system else 6, 18, 6)
        label = QLabel(text)
        self.chip = label
        self.system = system
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        lay.addStretch(1)
        lay.addWidget(label)
        lay.addStretch(1)
        self.restyle()

    def restyle(self):
        if self.system:
            self.chip.setStyleSheet(f"color: {theme.MUTED}; font-size: 9pt; background: {theme.CHIP}; border-radius: 10px; padding: 5px 12px;")
        else:
            self.chip.setStyleSheet(f"color: {theme.MUTED}; font-size: 8.5pt; font-weight: 600; background: {theme.CHIP}; border-radius: 10px; padding: 3px 12px;")


class ChatPage(QWidget):
    def __init__(self, app, key):
        super().__init__()
        self.app = app
        self.key = key
        self.bubbles: dict[int, Bubble] = {}
        self.last_day = None
        self.last_sender = None
        self.last_time = 0
        self.file_cards: dict = {}
        self.typing_sent = 0.0
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        head = QFrame()
        head.setObjectName("bar")
        head.setFixedHeight(theme.HEAD_H)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 8, 10, 8)
        hl.setSpacing(12)
        self.pic = QLabel()
        self.pic.setFixedSize(42, 42)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name = QLabel()
        self.name.setStyleSheet("font-size: 12pt; font-weight: 600;")
        self.state = QLabel()
        self.state.setObjectName("muted")
        names.addWidget(self.name)
        names.addWidget(self.state)
        info = QPushButton("Сведения")
        info.setObjectName("flat")
        info.clicked.connect(lambda: app.show_info(self.key))
        more = QToolButton()
        more.setObjectName("flat")
        more.setText("⋮")
        more.setToolTip("Действия")
        more.setStyleSheet("QToolButton { font-size: 15pt; padding: 2px 10px; }")
        self.more = more
        more.clicked.connect(self._menu)
        hl.addWidget(self.pic)
        hl.addLayout(names, 1)
        search = QPushButton("Поиск")
        search.setObjectName("flat")
        search.clicked.connect(lambda: app.search_messages(self.key))
        hl.addWidget(search)
        hl.addWidget(info)
        hl.addWidget(more)
        col.addWidget(head)

        self.notice = QFrame()
        self.notice.setObjectName("notice")
        nl = QHBoxLayout(self.notice)
        nl.setContentsMargins(16, 8, 12, 8)
        self.notice_text = QLabel()
        self.notice_text.setWordWrap(True)
        allow = QPushButton("Разрешить")
        allow.setObjectName("primary")
        allow.clicked.connect(lambda: app.answer_auth(self.key, 1))
        deny = QPushButton("Отклонить")
        deny.clicked.connect(lambda: app.answer_auth(self.key, 2))
        nl.addWidget(self.notice_text, 1)
        nl.addWidget(allow)
        nl.addWidget(deny)
        self.notice.hide()
        col.addWidget(self.notice)

        self.offline = QFrame()
        self.offline.setObjectName("offline")
        ol = QHBoxLayout(self.offline)
        ol.setContentsMargins(16, 6, 12, 6)
        self.offline_text = QLabel("Нет связи с сервером. Сообщения не отправляются.")
        ol.addWidget(self.offline_text, 1)
        self.offline.hide()
        col.addWidget(self.offline)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {theme.BG}; }}")
        self.feed = QWidget()
        self.feed.setStyleSheet(f"background: {theme.BG};")
        self.feed_lay = QVBoxLayout(self.feed)
        self.feed_lay.setContentsMargins(0, 10, 0, 12)
        self.feed_lay.setSpacing(0)
        self.feed_lay.addStretch(1)
        self.scroll.setWidget(self.feed)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._range_changed)
        self.stick = True
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        col.addWidget(self.scroll, 1)

        self.down_btn = QToolButton(self)
        self.down_btn.setText("↓")
        self.down_btn.setFixedSize(42, 42)
        self.down_btn.setToolTip("Вниз")
        self.down_btn.setStyleSheet(
            f"QToolButton {{ background: {theme.SURFACE}; color: {theme.TEXT}; border: 1px solid {theme.LINE};"
            " border-radius: 21px; font-size: 14pt; }"
        )
        self.down_btn.clicked.connect(self.scroll_down)
        self.down_btn.hide()
        self.setAcceptDrops(True)

        self.typing_bar = QLabel("печатает…")
        self.typing_bar.setStyleSheet(
            f"color: {theme.ACCENT}; background: {theme.SELECT}; font-weight: 600;"
            "padding: 6px 18px; border-top: 1px solid transparent;"
        )
        self.typing_bar.hide()
        col.addWidget(self.typing_bar)

        self.empty = QLabel("Сообщений пока нет.\nНапишите первым.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("muted")
        self.feed_lay.insertWidget(0, self.empty)

        self.back_to_chat = QPushButton("Вернуться к последним сообщениям")
        self.back_to_chat.clicked.connect(self.leave_context)
        self.back_to_chat.hide()
        col.addWidget(self.back_to_chat)
        self.archive = QScrollArea()
        self.archive.setWidgetResizable(True)
        self.archive.hide()
        col.addWidget(self.archive, 1)

        foot = QFrame()
        foot.setObjectName("footer")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(8, 6, 10, 8)
        fl.setSpacing(4)
        self.attach = QToolButton()
        self.attach.setObjectName("flat")
        self.attach.setAutoRaise(True)
        self.attach.setFixedSize(QSize(36, 36))
        self.attach.setIconSize(QSize(22, 22))
        self.attach.setCursor(Qt.PointingHandCursor)
        self.attach.setToolTip("Отправить файл")
        self.attach.clicked.connect(lambda: self.app.send_files(self.key))
        self.shot = QToolButton()
        self.shot.setObjectName("flat")
        self.shot.setAutoRaise(True)
        self.shot.setFixedSize(QSize(36, 36))
        self.shot.setIconSize(QSize(22, 22))
        self.shot.setCursor(Qt.PointingHandCursor)
        self.shot.setToolTip("Снимок экрана: область или весь экран")
        self.shot.clicked.connect(lambda: self.app.send_screenshot(self.key))
        self.pill = QFrame()
        self.pill.setObjectName("composer")
        pill = QHBoxLayout(self.pill)
        pill.setContentsMargins(2, 0, 2, 0)
        pill.setSpacing(0)
        self.smile = QToolButton()
        self.smile.setObjectName("flat")
        self.smile.setAutoRaise(True)
        self.smile.setFixedSize(QSize(34, 34))
        self.smile.setIconSize(QSize(22, 22))
        self.smile.setToolTip("Смайл")
        self.smile.setCursor(Qt.PointingHandCursor)
        self.smile.clicked.connect(lambda: self._emojis(True))
        self.smile.installEventFilter(self)
        self._emoji_box = None
        self._emoji_open = QTimer(self)
        self._emoji_open.setSingleShot(True)
        self._emoji_open.setInterval(80)
        self._emoji_open.timeout.connect(lambda: self._emojis(False))
        self.input = Composer(self)
        self.input.textChanged.connect(self._typing)
        self.input.textChanged.connect(self._sync_send)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedSize(QSize(40, 40))
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setStyleSheet("QPushButton { border-radius: 20px; font-size: 14pt; padding: 0; }")
        self.send_btn.setToolTip("Отправить")
        self.send_btn.clicked.connect(self.send)
        self.send_btn.hide()
        pill.addWidget(self.input, 1)
        pill.addWidget(self.smile, 0, Qt.AlignBottom)
        self.quick = QToolButton()
        self.quick.setObjectName("flat")
        self.quick.setAutoRaise(True)
        self.quick.setFixedSize(self.attach.size())
        self.quick.setIconSize(self.attach.iconSize())
        self.quick.setCursor(Qt.PointingHandCursor)
        self.quick.setAccessibleName("Готовые ответы")
        self.quick.setToolTip("Готовые ответы")
        self.quick.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.quick)
        menu.aboutToShow.connect(self.populate_replies)
        self.quick.setMenu(menu)
        fl.addWidget(self.quick, 0, Qt.AlignBottom)
        fl.addWidget(self.attach, 0, Qt.AlignBottom)
        fl.addWidget(self.shot, 0, Qt.AlignBottom)
        fl.addWidget(self.pill, 1)
        fl.addWidget(self.send_btn, 0, Qt.AlignBottom)
        col.addWidget(foot)
        self._style_composer()

        self.type_timer = QTimer(self)
        self.type_timer.setSingleShot(True)
        self.type_timer.timeout.connect(self.stop_typing)
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.timeout.connect(self.stash_draft)
        saved = (self.app.cfg.get("drafts") or {}).get(self._draft_id())
        if saved:
            self.input.blockSignals(True)
            self.input.set_message(saved)
            self.input.blockSignals(False)
        self._sync_send()
        QShortcut(QKeySequence("Alt+S"), self, self.send)
        QShortcut(QKeySequence("Alt+D"), self, self.attach.click)
        self.load_history()
        self.refresh()

    def person(self):
        return self.app.people.get(self.key)

    def _menu(self):
        menu = self.app.contact_menu(self.key, self, in_chat=True)
        menu.exec_(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _scrolled(self, value):
        bar = self.scroll.verticalScrollBar()
        self.stick = value >= bar.maximum() - 40
        self.down_btn.setVisible(not self.stick and bar.maximum() > 80)
        self._place_down()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_down()

    def _place_down(self):
        geo = self.scroll.geometry()
        self.down_btn.move(geo.right() - 54, geo.bottom() - 54)
        self.down_btn.raise_()

    def _draft_id(self) -> str:
        account, tid = self.key
        return f"{account}|{tid}"

    def stash_draft(self):
        drafts = dict(self.app.cfg.get("drafts") or {})
        text = self.input.message_text()
        if text.strip():
            drafts[self._draft_id()] = text
        else:
            drafts.pop(self._draft_id(), None)
        self.app.cfg["drafts"] = drafts
        self.app.cfg.save()
        self.app.roster.schedule()

    def reply_to(self, text: str):
        line = (text or "").strip().splitlines()
        quote = (line[0] if line else "")[:140]
        if not quote:
            return
        current = self.input.message_text()
        prefix = f"«{quote}»\n"
        if not current.startswith(prefix):
            self.input.set_message(prefix + current)
        cursor = self.input.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.input.setTextCursor(cursor)
        self.input.setFocus()

    def delete_local(self, bubble):
        record = getattr(bubble, "record", None)
        person = self.person()
        if record and person is not None:
            self.app.history.forget(person.account, person.tid, record)
            transient = self.app.volatile.get(self.key, [])
            if record in transient:
                transient.remove(record)
        uid = (record or {}).get("uid")
        if uid is not None:
            self.bubbles.pop(int(uid), None)
        fid = getattr(bubble, "fid", None)
        if fid:
            self.file_cards.pop(fid, None)
        bubble.setParent(None)
        bubble.deleteLater()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local and Path(local).is_file():
                paths.append(Path(local))
        if paths:
            self.app.send_paths(self.key, paths)
            event.acceptProposedAction()

    def show_context(self, rows, mid):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        for row_id, record in rows:
            if row_id == mid:
                stamp = datetime.fromtimestamp(record["t"]).strftime("%d.%m.%Y")
                marker = QLabel("Найденное сообщение · " + stamp)
                marker.setAlignment(Qt.AlignCenter)
                marker.setStyleSheet("background: #2044CB; color: white; padding: 6px;")
                layout.addWidget(marker)
            bubble = Bubble(self, record, False)
            layout.addWidget(bubble)
            if row_id == mid:
                target = bubble
                target.frame.setStyleSheet(target.frame.styleSheet() +
                                           "QFrame#bubble { border: 2px solid #3986FF; }")
        layout.addStretch()
        self.archive.setWidget(panel)
        self.scroll.hide()
        self.down_btn.hide()
        self.archive.show()
        self.back_to_chat.setText("Вернуться к последним сообщениям")
        self.back_to_chat.show()
        QTimer.singleShot(0, lambda: self.archive.widget() is panel and
                          self.archive.ensureWidgetVisible(target, 0, 100))

    def leave_context(self):
        self.archive.hide()
        if self.app.chat.is_reading(self.key):
            self.app.mark_read(self.key)
        self.back_to_chat.hide()
        self.scroll.show()
        self.scroll_down()

    def _range_changed(self, _lo, hi):
        if self.stick:
            self.scroll.verticalScrollBar().setValue(hi)

    def scroll_down(self):
        self.stick = True
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _style_composer(self):
        self.pill.setStyleSheet(
            f"QFrame#composer {{ background: {theme.FIELD}; border: none; border-radius: 20px; }}"
        )
        self.quick.setIcon(stroke_icon(ICON_REPLIES, 22, theme.MUTED))
        self.attach.setIcon(stroke_icon(ICON_CLIP, 22, theme.MUTED))
        self.shot.setIcon(stroke_icon(ICON_SHOT, 22, theme.MUTED))
        self.smile.setIcon(stroke_icon(ICON_SMILE.format(color=theme.MUTED), 22, theme.MUTED))
        self.input.restyle()

    def populate_replies(self):
        menu = self.quick.menu()
        menu.clear()
        for line in self.app.cfg.get("replies", "Привет\nПока").splitlines():
            text = line.strip()
            if text:
                menu.addAction(text.replace("&", "&&"), lambda checked=False, s=text: self.reply(s))
        if not menu.actions():
            menu.addAction("Добавить ответы в настройках…", self.app.open_settings)

    def reply(self, text):
        if self.app.cfg.get("instant_reply"):
            self.app.send_message(self.key, text)
        else:
            self.input.insertPlainText(text)
            self.input.setFocus()

    def _sync_send(self):
        self.send_btn.setVisible(bool(self.input.message_text().strip()))

    def restyle(self):
        self.scroll.setStyleSheet(f"QScrollArea {{ background: {theme.BG}; border: none; }}")
        self.feed.setStyleSheet(f"background: {theme.BG};")
        self._style_composer()
        self.down_btn.setStyleSheet(
            f"QToolButton {{ background: {theme.SURFACE}; color: {theme.TEXT}; border: 1px solid {theme.LINE};"
            " border-radius: 21px; font-size: 14pt; }"
        )
        self.typing_bar.setStyleSheet(
            f"color: {theme.ACCENT}; background: {theme.SELECT}; font-weight: 600;"
            "padding: 6px 18px; border-top: 1px solid transparent;"
        )
        for widget in self.feed.findChildren(QWidget):
            if isinstance(widget, (Bubble, FileBubble, Divider)):
                if isinstance(widget, FileBubble):
                    widget.apply(widget.record)
                else:
                    widget.restyle()
        self.refresh()

    def refresh(self):
        person = self.person()
        if person is None:
            return
        self.pic.setPixmap(avatar(person.name, person.account, 42, person.status, person.avatar_path()))
        self.name.setText(person.name)
        if person.typing:
            self.state.setText("печатает…")
            self.state.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 600; background: transparent;")
            self.typing_bar.setText(f"{person.name} печатает…")
            self.typing_bar.show()
        else:
            bits = [self.app.status_text(person)]
            profile = getattr(person, "profile", None) or {}
            who = " ".join(part for part in ((profile.get("first") or "").strip(), (profile.get("last") or "").strip()) if part)
            if who and who.casefold() != person.name.casefold():
                bits.append(who)
            city = (profile.get("city") or "").strip()
            if city:
                bits.append(city)
            if person.name.casefold() != person.account.casefold():
                bits.append(person.account)
            self.state.setText(" · ".join(bits))
            self.state.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
            self.typing_bar.hide()
        if person.auth_reason:
            self.notice_text.setText(f"<b>Запрос авторизации.</b> {person.auth_reason}")
            self.notice.show()
        else:
            self.notice.hide()
        online = self.app.state == "online"
        self.offline.setVisible(not online)
        self.send_btn.setEnabled(online)
        self.attach.setEnabled(online)
        self.shot.setEnabled(online)

    def eventFilter(self, obj, event):
        if obj is self.smile:
            if event.type() == QEvent.Enter:
                self._emoji_open.start()
            elif event.type() == QEvent.Leave:
                self._emoji_open.stop()
        return super().eventFilter(obj, event)

    def _emojis(self, toggle=False):
        if self._emoji_box is None:
            self._emoji_box = EmojiBox(self.input)
        box = self._emoji_box
        if box.isVisible():
            if toggle:
                box.hide()
            return
        box.adjustSize()
        left, _top, right, bottom = EmojiBox.PAD
        anchor = self.smile.mapToGlobal(QPoint(self.smile.width(), 0))
        x = anchor.x() - (box.width() - right) + 4
        y = anchor.y() - (box.height() - bottom) - 8
        screen = QApplication.screenAt(anchor) or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            x = max(area.left() + 4, min(x, area.right() - box.width() - 4))
            if y < area.top() + 4:
                y = self.smile.mapToGlobal(QPoint(0, self.smile.height())).y() + 8
            y = min(y, area.bottom() - box.height() - 4)
        box.move(int(x), int(y))
        box.show()
        box.move(int(x), int(y))
        box.raise_()
        box.setWindowOpacity(0.0)
        fade = QPropertyAnimation(box, b"windowOpacity", box)
        fade.setDuration(140)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        fade.start()
        box._fade_anim = fade

    def load_history(self):
        person = self.person()
        if person is None:
            return
        limit = max(person.unread, self.app.cfg.get("recent_count", 6))
        rows = self.app.history.read(person.account, person.tid, limit) if limit else []
        transient = self.app.volatile.get(person.key(), [])
        if transient and limit:
            rows.extend(transient[-limit:])
            rows.sort(key=lambda row: row.get("t", 0))
        done = {row.get("uid") for row in rows if row.get("kind") == "dlv"}
        for record in rows:
            if record.get("kind") == "dlv":
                continue
            if record.get("mine") and record.get("uid") in done:
                record = dict(record, delivered=True)
            self.add(record, scroll=False)
        QTimer.singleShot(0, self.scroll_down)

    def add(self, record: dict, scroll: bool = True):
        if scroll and not self.archive.isHidden() and record.get("mine"):
            self.leave_context()
        elif scroll and not self.archive.isHidden():
            self.back_to_chat.setText("Новые сообщения · Вернуться к переписке")
        self.empty.hide()
        ts = int(record.get("t", time.time()))
        day = datetime.fromtimestamp(ts).date()
        if day != self.last_day:
            self.feed_lay.insertWidget(self.feed_lay.count() - 1, Divider(day_title(ts)))
            self.last_day = day
            self.last_sender = None
        if record.get("kind") == "sys":
            lifted = self._file_notice(record)
            if lifted is not None:
                record = lifted
            else:
                self.feed_lay.insertWidget(self.feed_lay.count() - 1, Divider(record.get("text", ""), system=True))
                self.last_sender = None
                return
        if record.get("kind") == "file":
            if record.get("phase") in ("offer", "wait", "progress") and record.get("fid") not in self.app.files:
                record = dict(record, phase="error", detail="Передача прервана")
            bubble = FileBubble(self.app, record)
            self.file_cards[record.get("fid") or id(bubble)] = bubble
            self.feed_lay.insertWidget(self.feed_lay.count() - 1, bubble)
            self.last_sender = None
            if scroll:
                _rise(bubble)
                QTimer.singleShot(0, self.scroll_down)
            return
        sender = bool(record.get("mine"))
        compact = sender == self.last_sender and ts - self.last_time < GROUP_GAP
        bubble = Bubble(self, record, compact)
        if sender and record.get("uid") is not None:
            self.bubbles[int(record["uid"])] = bubble
        self.feed_lay.insertWidget(self.feed_lay.count() - 1, bubble)
        self.last_sender = sender
        self.last_time = ts
        if scroll:
            _rise(bubble)
            QTimer.singleShot(0, self.scroll_down)

    def _file_notice(self, record: dict):
        text = (record.get("text") or "").strip()
        match = re.match(r"^(Отправка файла|Отправлен файл|Получен файл|Вам отправили файл):\s*(.+)$", text)
        if match is None:
            return None
        name = re.sub(r"\s*\([^)]*\)\s*$", "", match.group(2)).strip()
        path = self.app.locate_file(name)
        mine = match.group(1).startswith("Отправ")
        size = 0
        if path:
            try:
                size = Path(path).stat().st_size
            except OSError:
                size = 0
        return {
            "kind": "file",
            "fid": f"hist:{name}:{int(record.get('t') or 0)}",
            "mine": mine,
            "title": name or "Файл",
            "size": size,
            "t": record.get("t") or int(time.time()),
            "phase": "done" if path else "error",
            "detail": path or f"Не найден в {self.app._downloads()}",
            "paths": [path] if path else [],
            "incoming": not mine,
        }

    def upsert_file(self, record: dict):
        fid = record.get("fid")
        widget = self.file_cards.get(fid)
        if isinstance(widget, FileBubble):
            widget.apply(record)
            return
        self.add(record)

    def delivered(self, uid: int) -> bool:
        bubble = self.bubbles.get(uid)
        if bubble is None:
            return False
        bubble.delivered()
        return True

    def send(self):
        text = self.input.message_text().strip()
        if not text:
            return
        if len(text) > 8000:
            self.app.flash("Сообщение слишком длинное")
            return
        if self.app.send_message(self.key, text):
            self.input.clear()
            self.stop_typing()
            self.stash_draft()

    def _typing(self):
        self.draft_timer.start(400)
        if self.app.state != "online" or not self.input.message_text().strip():
            return
        now = time.time()
        if now - self.typing_sent > 4:
            self.typing_sent = now
            self.app.send_typing(self.key, True)
        self.type_timer.start(5000)

    def stop_typing(self):
        self.type_timer.stop()
        if self.typing_sent:
            self.typing_sent = 0.0
            self.app.send_typing(self.key, False)

    def clear_feed(self):
        self.leave_context()
        while self.feed_lay.count() > 1:
            item = self.feed_lay.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.empty:
                widget.deleteLater()
        self.feed_lay.insertWidget(0, self.empty)
        self.empty.show()
        self.bubbles.clear()
        self.file_cards.clear()
        self.last_day = None
        self.last_sender = None


class ChatWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.pages: dict = {}
        self.setWindowIcon(app_icon())
        self.setWindowTitle("Bimoid — переписка")
        self.resize(760, 640)
        self.setMinimumSize(560, 420)
        geo = app.cfg.get("chat_geometry")
        if isinstance(geo, str):
            self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(False)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.ElideNone)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.tabCloseRequested.connect(self.close_index)
        self.tabs.currentChanged.connect(self.current_changed)
        self.setCentralWidget(self.tabs)
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(lambda: app.search_messages(self.current_key()))
        QShortcut(QKeySequence("Ctrl+Shift+F"), self).activated.connect(lambda: app.search_messages())
        for n in range(9):
            QShortcut(QKeySequence(f"Alt+{n+1}"), self.tabs).activated.connect(
                lambda i=n: self.tabs.setCurrentIndex(i) if i < self.tabs.count() else None
            )
        QShortcut(QKeySequence("Ctrl+W"), self.tabs).activated.connect(lambda: self.close_index(self.tabs.currentIndex()))
        QShortcut(QKeySequence("Ctrl+Tab"), self.tabs).activated.connect(lambda: self.step(1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self.tabs).activated.connect(lambda: self.step(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self.tabs).activated.connect(lambda: self.step(-1))
        QShortcut(QKeySequence("Ctrl+PgUp"), self.tabs).activated.connect(lambda: self.step(-1))
        QShortcut(QKeySequence("Esc"), self).activated.connect(self.close)

    def step(self, delta: int):
        count = self.tabs.count()
        if count:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + delta) % count)

    def page(self, key, create: bool = True):
        page = self.pages.get(key)
        if page is None and create:
            page = ChatPage(self.app, key)
            self.pages[key] = page
            idx = self.tabs.addTab(page, "")
            close = QToolButton()
            close.setText("×")
            close.setCursor(Qt.PointingHandCursor)
            close.setAutoRaise(True)
            close.setFixedSize(18, 18)
            close.setStyleSheet("QToolButton { border: none; color: #7B8794; font-weight: 700; background: transparent; } QToolButton:hover { color: #C10413; }")
            close.clicked.connect(lambda _=False, p=page: self.close_page(p))
            self.tabs.tabBar().setTabButton(idx, QTabBar.RightSide, close)
            self.update_tab(key)
        return page

    def set_tabbar(self, visible: bool):
        self.tabs.tabBar().setVisible(visible)

    def fit_beside(self, roster):
        """Окно переписки справа от списка, не уже своего минимума."""
        self.setMinimumSize(680, 520)
        screen = self.screen() or roster.screen()
        avail = screen.availableGeometry() if screen is not None else None
        if self.width() < 680 or self.height() < 520:
            height = 700
            if avail is not None:
                height = min(height, avail.height() - 32)
            self.resize(820, max(520, height))
        geo = self.frameGeometry()
        roster_geo = roster.frameGeometry()
        offscreen = avail is not None and not avail.contains(geo.center())
        covers = roster_geo.intersects(geo) and geo.left() < roster_geo.right() - 24
        if offscreen or covers or geo.width() < 680:
            x = roster_geo.right() + 12
            y = roster_geo.top()
            if avail is not None:
                x = min(max(avail.left() + 8, x), max(avail.left() + 8, avail.right() - self.width() - 8))
                y = min(max(avail.top() + 8, y), max(avail.top() + 8, avail.bottom() - self.height() - 8))
            self.move(x, y)

    def close_page(self, page):
        idx = self.tabs.indexOf(page)
        if idx >= 0:
            self.close_index(idx)

    def open(self, key, focus: bool = True):
        page = self.page(key)
        if focus:
            self.tabs.setCurrentWidget(page)
            if self.app.joined:
                self.app.present(self.app.roster)
                page.input.setFocus()
                return page
            self.app.present(self)
            page.input.setFocus()
        return page

    def current_key(self):
        page = self.tabs.currentWidget()
        return page.key if page is not None else None

    def is_reading(self, key) -> bool:
        if self.current_key() != key:
            return False
        window = self.app.roster if self.app.joined else self
        page = self.pages.get(key)
        return (page is not None and page.archive.isHidden() and window.isVisible()
                and window.isActiveWindow() and not window.isMinimized())

    def update_tab(self, key):
        page = self.pages.get(key)
        person = self.app.people.get(key)
        if page is None or person is None:
            return
        idx = self.tabs.indexOf(page)
        title = person.name if len(person.name) <= 22 else person.name[:21] + "…"
        if person.unread:
            title += f" ({person.unread})"
        self.tabs.setTabText(idx, title)
        self.tabs.setTabIcon(idx, status_dot(person.status))
        self.tabs.setTabToolTip(idx, f"{person.name}\n{person.account}")
        page.refresh()
        if self.current_key() == key:
            self.setWindowTitle(f"{person.name} — Bimoid")

    def current_changed(self, _idx):
        key = self.current_key()
        if key is not None:
            self.app.mark_read(key)
            self.update_tab(key)
            page = self.pages.get(key)
            if page:
                page.input.setFocus()

    def close_index(self, idx: int):
        page = self.tabs.widget(idx)
        if page is None:
            return
        page.stop_typing()
        self.tabs.removeTab(idx)
        self.pages.pop(page.key, None)
        page.deleteLater()
        if not self.tabs.count():
            self.hide()

    def refresh_all(self):
        for key in list(self.pages):
            self.update_tab(key)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            key = self.current_key()
            if key is not None:
                self.app.mark_read(key)

    def closeEvent(self, event):
        self.app.save_geometry()
        for page in self.pages.values():
            page.stop_typing()
        if self.app.cfg.get("close_tabs"):
            self.app.close_all_chats()
        event.accept()
