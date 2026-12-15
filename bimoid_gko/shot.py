"""Снимок экрана: весь кадр или прямоугольник, который выделяет пользователь."""

from __future__ import annotations

from PyQt5.QtCore import QPoint, QRect, Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QShortcut, QWidget


def grab_desktop():
    """Картинка всего рабочего стола и её левый верхний угол на экране."""
    screens = QApplication.screens()
    if not screens:
        return None
    bounds = screens[0].geometry()
    shots = []
    for screen in screens:
        pix = screen.grabWindow(0)
        geo = screen.geometry()
        bounds = bounds.united(geo)
        if pix.isNull() or pix.width() < 2 or geo.width() < 2:
            continue
        ratio = pix.width() / float(geo.width())
        if ratio > 1.05:
            pix.setDevicePixelRatio(ratio)
        shots.append((geo, pix))
    if not shots:
        return None
    if len(shots) == 1 and shots[0][0].topLeft() == bounds.topLeft():
        return shots[0][1], bounds.topLeft()
    ratio = shots[0][1].devicePixelRatio() or 1.0
    image = QImage(
        max(1, int(bounds.width() * ratio)),
        max(1, int(bounds.height() * ratio)),
        QImage.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.black)
    painter = QPainter(image)
    for geo, pix in shots:
        painter.drawPixmap(geo.topLeft() - bounds.topLeft(), pix)
    painter.end()
    return QPixmap.fromImage(image), bounds.topLeft()


def _restore(windows) -> None:
    for window in windows:
        if window is None:
            continue
        window.show()
        window.raise_()
    if windows and windows[0] is not None:
        windows[0].activateWindow()


class RegionOverlay(QWidget):
    """Затемнённый кадр экрана. Мышью выделяется область, Enter отправляет всё."""

    def __init__(self, pix: QPixmap, origin: QPoint, windows, done):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.pix = pix
        self._windows = list(windows)
        self._done = done
        self._closed = False
        self.anchor = None
        self.current = None
        ratio = pix.devicePixelRatio() or 1.0
        self.setGeometry(origin.x(), origin.y(), int(pix.width() / ratio), int(pix.height() / ratio))
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self.bar = QWidget(self)
        self.bar.setAttribute(Qt.WA_StyledBackground, True)
        self.bar.setStyleSheet("QWidget#shotbar { background: rgba(16, 24, 32, 220); border-radius: 14px; }")
        self.bar.setObjectName("shotbar")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(14, 8, 8, 8)
        row.setSpacing(12)
        hint = QLabel("Выделите область")
        hint.setStyleSheet("color: white; background: transparent; font-size: 11pt;")
        full = QPushButton("Весь экран")
        full.setCursor(Qt.PointingHandCursor)
        full.setStyleSheet(
            "QPushButton { background: white; color: #16212C; border: none; border-radius: 9px;"
            " padding: 6px 12px; font-weight: 600; }"
            "QPushButton:hover { background: #E8EEF6; }"
        )
        full.clicked.connect(self._full)
        row.addWidget(hint)
        row.addWidget(full)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self._cancel)
        QShortcut(QKeySequence(Qt.Key_Return), self, self._full)
        QShortcut(QKeySequence(Qt.Key_Enter), self, self._full)

    def showEvent(self, event):
        super().showEvent(event)
        self._place_bar()
        self.setFocus()

    def _place_bar(self):
        self.bar.adjustSize()
        self.bar.move(max(12, (self.width() - self.bar.width()) // 2), 18)
        self.bar.raise_()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.pix)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 90))
        if self.anchor is None or self.current is None:
            return
        rect = QRect(self.anchor, self.current).normalized()
        painter.setClipRect(rect)
        painter.drawPixmap(0, 0, self.pix)
        painter.setClipping(False)
        painter.setPen(QPen(QColor("#FFFFFF"), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = event.pos()
            self.current = event.pos()
            self.update()

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.current = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.anchor is None or event.button() != Qt.LeftButton:
            return
        rect = QRect(self.anchor, event.pos()).normalized()
        self.anchor = None
        self.current = None
        if rect.width() < 12 or rect.height() < 12:
            self.update()
            return
        self._send(self._crop(rect))

    def _device_rect(self, rect: QRect) -> QRect:
        ratio = self.pix.devicePixelRatio() or 1.0
        return QRect(
            int(rect.x() * ratio),
            int(rect.y() * ratio),
            max(1, int(rect.width() * ratio)),
            max(1, int(rect.height() * ratio)),
        )

    def _crop(self, rect: QRect) -> QImage:
        return self.pix.copy(self._device_rect(rect)).toImage()

    def _full(self):
        self._send(self.pix.toImage())

    def _cancel(self):
        self._send(None)

    def _send(self, image: QImage):
        if self._closed:
            return
        self._closed = True
        done = self._done
        windows = self._windows
        self.hide()
        _restore(windows)
        self.deleteLater()
        done(image)


def capture_screen(windows, done, holder: dict) -> None:
    """Прячет окна программы, снимает стол и показывает выделение области."""
    for window in windows:
        if window is not None and window.isVisible():
            window.hide()
    QApplication.processEvents()

    def shoot():
        grabbed = grab_desktop()
        if grabbed is None:
            _restore(windows)
            done(QImage())
            return
        pix, origin = grabbed
        overlay = RegionOverlay(pix, origin, windows, done)
        holder["overlay"] = overlay
        overlay.destroyed.connect(lambda: holder.pop("overlay", None))
        overlay.show()
        overlay.raise_()
        overlay.activateWindow()

    QTimer.singleShot(280, shoot)
