"""Окно переписки: вкладки собеседников, лента сообщений, поле ввода."""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QByteArray, QEasingCurve, QEvent, QPoint, QPropertyAnimation, QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QPainter, QPixmap, QTextCursor, QTextDocument, QTextImageFormat, QTextOption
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
from bimoid_gko.widgets import app_icon, avatar, day_title, message_checks, status_dot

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
        path = emoji.path_for(filename) if filename else None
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
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            shift = bool(event.modifiers() & Qt.ShiftModifier)
            ctrl = bool(event.modifiers() & Qt.ControlModifier)
            if self.page.app.cfg.get("enter_sends", True):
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
        self.frame.setStyleSheet(
            "QFrame#bubble { background: %s; border: %s; border-radius: 16px; }"
            "QLabel { background: transparent; border: none; }"
            % (theme.MINE if mine else theme.THEIRS, "none" if mine else f"1px solid {theme.LINE}")
        )
        link = "#FFFFFF" if mine else theme.ACCENT
        self.body.setStyleSheet(f"color: {'#FFFFFF' if mine else theme.TEXT};")
        alone = emoji.lone_files(self.raw)
        if alone and len(alone) <= 3:
            self._show_alone(alone)
        else:
            self.lone.hide()
            self.body.show()
            metrics = QFontMetrics(self.body.font())
            lines = (self.raw or "").splitlines() or [""]
            widest = max(metrics.horizontalAdvance(line) for line in lines)
            self.body.setMinimumWidth(min(BUBBLE_MAX, widest + 4))
            html_text = emoji.render(self.raw, 16).replace("<a ", f'<a style="color:{link};" ')
            self.body.setText(html_text)
        self.stamp.setStyleSheet(f"color: {'#D6E6FB' if mine else theme.MUTED}; font-size: 8pt;")
        if self.mark is not None:
            self.mark.setPixmap(message_checks(self.done))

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
            label = QLabel()
            pix = QPixmap(str(path))
            if not pix.isNull() and pix.width() != size:
                pix = pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            label.setPixmap(pix)
            label.setFixedSize(size, size)
            self.lone_lay.addWidget(label)
        self.body.hide()
        self.body.setMinimumWidth(0)
        self.lone.show()

    def delivered(self):
        self.done = True
        self.record["delivered"] = True
        if self.mark is not None:
            self.mark.setPixmap(message_checks(True))

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("Ответить", lambda: self.page.reply_to(self.raw))
        menu.addAction("Копировать", lambda: QApplication.clipboard().setText(self.raw))
        menu.addAction("Удалить у себя", lambda: self.page.delete_local(self))
        menu.exec_(event.globalPos())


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
        inner.addWidget(self.badge)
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
        pm = QPixmap(48, 48)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        fill = QColor("#FFFFFF") if mine else QColor(theme.BRAND)
        ink = QColor(theme.BRAND) if mine else QColor("#FFFFFF")
        if pending:
            fill = QColor("#8E9BA8")
            ink = QColor("#FFFFFF")
        elif phase == "error":
            fill = QColor("#C10413")
            ink = QColor("#FFFFFF")
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(0, 0, 48, 48, 12, 12)
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(8 if len(ext) > 3 else 9)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(pm.rect(), Qt.AlignCenter, ext or "FILE")
        painter.end()
        self.badge.setPixmap(pm)

    def apply(self, record: dict):
        self.record = dict(record)
        self.fid = record.get("fid") or self.fid
        mine = bool(record.get("mine"))
        phase = record.get("phase") or ""
        pending = phase == "offer" and not mine
        if pending:
            bubble_bg, bubble_border = ("#343A42", theme.LINE) if theme.BG == "#1A1D21" else ("#E6E9ED", theme.LINE)
        elif mine:
            bubble_bg, bubble_border = theme.MINE, "transparent"
        else:
            bubble_bg, bubble_border = theme.THEIRS, theme.LINE
        self.frame.setStyleSheet(
            "QFrame#filebubble { background: %s; border: 1px solid %s; border-radius: 14px; }"
            % (bubble_bg, bubble_border)
        )
        name = record.get("title") or "Файл"
        ext = ""
        if "." in name and not name.startswith("."):
            ext = name.rsplit(".", 1)[-1][:4].upper()
        self._badge(ext, mine, phase, pending)
        if pending:
            ink, muted = theme.TEXT, theme.MUTED
        else:
            ink = "#FFFFFF" if mine else theme.TEXT
            muted = "#D6E6FB" if mine else theme.MUTED
        self.title.setStyleSheet(f"font-weight: 600; color: {ink}; background: transparent;")
        self.detail.setStyleSheet(f"color: {muted}; font-size: 8.5pt; background: transparent;")
        metrics = QFontMetrics(self.title.font())
        self.title.setText(metrics.elidedText(name, Qt.ElideMiddle, 210))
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
        self.bar.setVisible(phase == "progress")
        self.bar.setValue(max(0, min(100, int(record.get("ratio") or 0))))
        self.yes.setVisible(pending)
        self.no.setVisible(pending)

    def _click(self, event):
        if event.button() == Qt.LeftButton:
            self.app.activate_file(self.fid)
        elif event.button() == Qt.RightButton:
            self.app.file_menu(self.fid, event.globalPos())


class EmojiBox(QFrame):
    """Смайлы штатного Bimoid. В текст вставляется код, собеседник видит ту же картинку."""

    def __init__(self, composer):
        super().__init__(composer.window(), Qt.Popup | Qt.FramelessWindowHint)
        self.composer = composer
        self.setFixedSize(360, 280)
        self.setStyleSheet(
            f"QFrame {{ background: {theme.SURFACE}; border: 1px solid {theme.LINE}; border-radius: 16px; }}"
            "QToolButton { border: none; border-radius: 8px; background: transparent; }"
            f"QToolButton:hover {{ background: {theme.HOVER}; }}"
        )
        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(84, 84)
        self.preview.setStyleSheet(
            f"QLabel {{ background: {theme.SURFACE}; border: 1px solid {theme.LINE}; border-radius: 20px; }}"
        )
        self.preview.hide()
        self._preview_hide = QTimer(self)
        self._preview_hide.setSingleShot(True)
        self._preview_hide.setInterval(70)
        self._preview_hide.timeout.connect(self.preview.hide)
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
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
            button.setIconSize(QSize(26, 26))
            button.setToolTip(code)
            picture = QPixmap(str(emoji.path_for(filename)))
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
        path = emoji.path_for(button.property("file") or "")
        pix = QPixmap(str(path))
        if pix.isNull():
            return
        pix = pix.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        fresh = not self.preview.isVisible()
        self.preview.setPixmap(pix)
        top = button.mapTo(self, QPoint(0, 0))
        x = top.x() + button.width() // 2 - self.preview.width() // 2
        y = top.y() - self.preview.height() - 6
        if y < 4:
            y = top.y() + button.height() + 6
        x = max(4, min(x, self.width() - self.preview.width() - 4))
        self.preview.move(x, y)
        self.preview.show()
        self.preview.raise_()
        if fresh:
            _fade(self.preview, 120)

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
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 10, 10, 10)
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

        self.find_bar = QLineEdit()
        self.find_bar.setPlaceholderText("Поиск в переписке")
        self.find_bar.setClearButtonEnabled(True)
        self.find_bar.textChanged.connect(self._find)
        self.find_bar.hide()
        col.addWidget(self.find_bar)

        foot = QFrame()
        foot.setObjectName("footer")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(8, 6, 10, 8)
        fl.setSpacing(4)
        self.attach = QPushButton("📎")
        self.attach.setObjectName("flat")
        self.attach.setFixedSize(QSize(36, 36))
        self.attach.setToolTip("Отправить файл")
        self.attach.clicked.connect(lambda: self.app.send_files(self.key))
        self.shot = QPushButton("▣")
        self.shot.setObjectName("flat")
        self.shot.setFixedSize(QSize(36, 36))
        self.shot.setToolTip("Отправить снимок экрана")
        self.shot.clicked.connect(lambda: self.app.send_screenshot(self.key))
        self.pill = QFrame()
        self.pill.setObjectName("composer")
        pill = QHBoxLayout(self.pill)
        pill.setContentsMargins(2, 0, 2, 0)
        pill.setSpacing(0)
        self.smile = QPushButton("☺")
        self.smile.setObjectName("flat")
        self.smile.setFixedSize(QSize(34, 34))
        self.smile.setToolTip("Смайл")
        self.smile.setCursor(Qt.PointingHandCursor)
        self.smile.clicked.connect(self._emojis)
        self.smile.installEventFilter(self)
        self._emoji_box = None
        self._emoji_open = QTimer(self)
        self._emoji_open.setSingleShot(True)
        self._emoji_open.setInterval(80)
        self._emoji_open.timeout.connect(self._emojis)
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
            self.input.set_message(saved)
        self._sync_send()
        QShortcut(QKeySequence("Ctrl+F"), self, self._toggle_find)
        QShortcut(QKeySequence("Escape"), self.find_bar, self.find_bar.hide)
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

    def _toggle_find(self):
        self.find_bar.setVisible(not self.find_bar.isVisible())
        if self.find_bar.isVisible():
            self.find_bar.setFocus()
            self.find_bar.selectAll()

    def _find(self, text: str):
        needle = (text or "").casefold().strip()
        if not needle:
            return
        for widget in self.feed.findChildren(Bubble):
            if needle in (widget.raw or "").casefold():
                self.scroll.ensureWidgetVisible(widget)
                return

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
        self.input.restyle()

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

    def _emojis(self):
        if self._emoji_box is None:
            self._emoji_box = EmojiBox(self.input)
        box = self._emoji_box
        if box.isVisible():
            return
        point = self.smile.mapToGlobal(self.smile.rect().topLeft())
        box.adjustSize()
        end = QPoint(point.x(), point.y() - box.height() - 4)
        box.move(end.x(), end.y() + 12)
        box.show()
        box.raise_()
        slide = QPropertyAnimation(box, b"pos", box)
        slide.setDuration(160)
        slide.setStartValue(QPoint(end.x(), end.y() + 12))
        slide.setEndValue(end)
        slide.setEasingCurve(QEasingCurve.OutCubic)
        slide.start()
        box._slide_anim = slide
        _fade(box, 160)

    def load_history(self):
        person = self.person()
        if person is None:
            return
        rows = self.app.history.read(person.account, person.tid, 400)
        done = {row.get("uid") for row in rows if row.get("kind") == "dlv"}
        for record in rows:
            if record.get("kind") == "dlv":
                continue
            if record.get("mine") and record.get("uid") in done:
                record = dict(record, delivered=True)
            self.add(record, scroll=False)
        QTimer.singleShot(0, self.scroll_down)

    def add(self, record: dict, scroll: bool = True):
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
        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(lambda: self.close_index(self.tabs.currentIndex()))
        QShortcut(QKeySequence("Ctrl+Tab"), self).activated.connect(lambda: self.step(1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self).activated.connect(lambda: self.step(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self).activated.connect(lambda: self.step(-1))
        QShortcut(QKeySequence("Ctrl+PgUp"), self).activated.connect(lambda: self.step(-1))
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

    def close_page(self, page):
        idx = self.tabs.indexOf(page)
        if idx >= 0:
            self.close_index(idx)

    def open(self, key, focus: bool = True):
        page = self.page(key)
        if focus:
            self.tabs.setCurrentWidget(page)
            if self.app.joined:
                self.app.roster.show()
                self.app.roster.raise_()
                self.app.roster.activateWindow()
                page.input.setFocus()
                return page
            if self.isMinimized():
                self.showNormal()
            self.show()
            self.raise_()
            self.activateWindow()
            page.input.setFocus()
        return page

    def current_key(self):
        page = self.tabs.currentWidget()
        return page.key if page is not None else None

    def is_reading(self, key) -> bool:
        if self.current_key() != key:
            return False
        window = self.app.roster if self.app.joined else self
        return window.isVisible() and window.isActiveWindow() and not window.isMinimized()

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
        event.accept()
