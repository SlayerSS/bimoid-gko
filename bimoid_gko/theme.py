"""Оформление: собственная светлая палитра, чтобы тёмная тема Plasma не ломала списки и меню."""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication, QStyleFactory

BRAND = "#092AD6"
ACCENT = "#092AD6"
ACCENT_HOVER = "#071EB0"
BG = "#F5F7FA"
SURFACE = "#FFFFFF"
LINE = "#DDE4EC"
TEXT = "#16212C"
MUTED = "#6B7A88"
DANGER = "#C10413"
MINE = "#092AD6"
THEIRS = "#FFFFFF"
HOVER = "#F2F6FA"
SELECT = "#E6F0FD"
FIELD = "#F1F4F8"
CHIP = "#E9EEF4"
PRESS = "#E3EAF2"
HEAD_H = 80

STATUS_COLORS = {
    "online": "#2FB36B",
    "away": "#E8A317",
    "dnd": "#D64545",
    "invisible": "#8E9BA8",
    "offline": "#C3CBD3",
}

def qss() -> str:
    return f"""
* {{ outline: none; }}
QWidget {{ color: {TEXT}; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {TEXT}; color: white; border: none; padding: 5px 8px; border-radius: 6px; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox {{
    background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px;
    padding: 7px 10px; selection-background-color: {ACCENT}; selection-color: white;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ color: {MUTED}; background: {FIELD}; }}

QComboBox {{
    background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px;
    padding: 6px 30px 6px 10px; min-height: 22px;
}}
QComboBox:hover {{ border-color: #C5D0DB; }}
QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; color: {TEXT}; border: 1px solid {LINE};
    selection-background-color: {SELECT}; selection-color: {TEXT}; padding: 4px;
}}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; }}

QPushButton {{
    background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px;
    padding: 7px 14px; color: {TEXT};
}}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {PRESS}; }}
QPushButton:disabled {{ color: #A9B4BF; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #A9C6EF; }}
QPushButton#danger {{ color: {DANGER}; }}
QPushButton#flat, QToolButton#flat {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QPushButton#flat:hover, QToolButton#flat:hover {{ background: {HOVER}; }}
QToolButton#flat::menu-indicator {{ image: none; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT}; padding: 2px; }}
QPushButton#link:hover {{ text-decoration: underline; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {LINE}; background: {SURFACE}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(@CHECK@); }}

QMenu {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 6px; color: {TEXT}; }}
QMenu::item:selected {{ background: {SELECT}; }}
QMenu::item:disabled {{ color: #A9B4BF; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BAR}; border-radius: 3px; min-height: 30px; margin: 0 2px; }}
QScrollBar::handle:vertical:hover {{ background: {BAR_HOVER}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ height: 0; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ background: {SURFACE}; }}
QTabBar::tab {{
    background: transparent; border: none; padding: 8px 14px 8px 10px; margin: 4px 10px 0 0;
    color: {MUTED}; border-bottom: 2px solid transparent; min-width: 72px;
}}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; font-weight: 600; background: {HOVER}; border-radius: 8px 8px 0 0; }}
QTabBar::tab:hover {{ color: {TEXT}; background: {HOVER}; border-radius: 8px 8px 0 0; }}

QTreeView, QListView, QTableView, QHeaderView {{ background: {SURFACE}; color: {TEXT}; alternate-background-color: {ALT}; }}
QHeaderView::section {{ background: {SURFACE}; color: {TEXT}; border: none; border-bottom: 1px solid {LINE}; padding: 4px 8px; }}
QListWidget {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {SELECT}; color: {TEXT}; }}

QScrollArea {{ border: none; background: transparent; }}
QLabel#h1 {{ font-size: 20pt; font-weight: 700; color: {BRAND}; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 8.5pt; }}
QLabel#error {{ color: {DANGER}; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#bar {{ background: {SURFACE}; border-bottom: 1px solid {LINE}; }}
QFrame#footer {{ background: {SURFACE}; border-top: 1px solid {LINE}; }}
QFrame#notice {{ background: {NOTICE}; color: {TEXT}; border-bottom: 1px solid {NOTICE_LINE}; }}
QFrame#offline {{ background: {OFFLINE}; color: {TEXT}; border-bottom: 1px solid {OFFLINE_LINE}; }}
QFrame#brandstripe {{ border: none; border-radius: 1px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #C10413, stop:0.499 #C10413, stop:0.501 #092AD6, stop:1 #092AD6); }}
QProgressBar {{ border: none; background: {TRACK}; border-radius: 3px; min-height: 6px; max-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
"""


def use(mode: str) -> None:
    global BG, SURFACE, LINE, TEXT, MUTED, MINE, THEIRS, HOVER, SELECT, FIELD, CHIP, PRESS, ACCENT, ACCENT_HOVER
    global ALT, BAR, BAR_HOVER, NOTICE, NOTICE_LINE, OFFLINE, OFFLINE_LINE, TRACK, MID, DARK, SHADOW
    if mode == "dark":
        BG, SURFACE, LINE = "#1A1D21", "#24282E", "#3A414A"
        TEXT, MUTED = "#F2F4F7", "#9AA6B2"
        MINE, THEIRS = "#2A45B8", "#2E343C"
        HOVER, SELECT, FIELD, CHIP, PRESS = "#2C323A", "#243456", "#1E2228", "#323840", "#343B44"
        ACCENT, ACCENT_HOVER = "#3D5EF5", "#2F4AD6"
        ALT, BAR, BAR_HOVER = "#2A3038", "#4A5562", "#62707E"
        NOTICE, NOTICE_LINE = "#3A3424", "#5C5136"
        OFFLINE, OFFLINE_LINE = "#3A2428", "#5C343A"
        TRACK, MID, DARK, SHADOW = "#3A414A", "#4A5562", "#6E7C8A", "#101216"
        return
    BG, SURFACE, LINE = "#F5F7FA", "#FFFFFF", "#DDE4EC"
    TEXT, MUTED = "#16212C", "#6B7A88"
    MINE, THEIRS = "#092AD6", "#FFFFFF"
    HOVER, SELECT, FIELD, CHIP, PRESS = "#F2F6FA", "#E6F0FD", "#F1F4F8", "#E9EEF4", "#E3EAF2"
    ACCENT, ACCENT_HOVER = "#092AD6", "#071EB0"
    ALT, BAR, BAR_HOVER = "#F7F9FC", "#C9D3DD", "#AEBBC8"
    NOTICE, NOTICE_LINE = "#FFF7E6", "#F3E2BD"
    OFFLINE, OFFLINE_LINE = "#FDECEC", "#F5CFCF"
    TRACK, MID, DARK, SHADOW = "#E6EEF6", "#C9D3DD", "#9AA7B4", "#5E6B78"


def apply(app: QApplication, mode: str = "light", family: str = "", size: float = 10) -> None:
    use("dark" if mode == "dark" else "light")
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = QPalette()
    roles = {
        QPalette.Window: BG,
        QPalette.WindowText: TEXT,
        QPalette.Base: SURFACE,
        QPalette.AlternateBase: ALT,
        QPalette.Text: TEXT,
        QPalette.Button: SURFACE,
        QPalette.ButtonText: TEXT,
        QPalette.ToolTipBase: TEXT,
        QPalette.ToolTipText: "#FFFFFF",
        QPalette.Highlight: ACCENT,
        QPalette.HighlightedText: "#FFFFFF",
        QPalette.Link: ACCENT,
        QPalette.PlaceholderText: MUTED,
        QPalette.BrightText: "#FFFFFF",
        QPalette.Light: SURFACE,
        QPalette.Midlight: FIELD,
        QPalette.Mid: MID,
        QPalette.Dark: DARK,
        QPalette.Shadow: SHADOW,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor("#A9B4BF"))
    app.setPalette(pal)
    font = QFont(family or app.font().family())
    font.setPointSizeF(max(9.0, float(size or 10)))
    app.setFont(font)
    app.setStyleSheet(qss().replace("@CHECK@", _check_image()))


def _check_image() -> str:
    path = Path.home() / ".cache" / "bimoid-gko" / "check.png"
    if not path.exists():
        image = QImage(36, 36, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#FFFFFF"), 4.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(9, 18.6), QPointF(15, 24.6), QPointF(27, 11.4)]))
        p.end()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(str(path), "PNG")
        except OSError:
            return ""
    return path.as_posix()


def status_kind(status: int) -> str:
    if status < 0:
        return "offline"
    if status == 10:
        return "dnd"
    if status in (6, 7, 8, 9):
        return "away"
    if status in (1, 2):
        return "invisible"
    return "online"


def status_color(status: int) -> str:
    return STATUS_COLORS[status_kind(status)]
