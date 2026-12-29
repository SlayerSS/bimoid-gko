"""Главное окно: профиль, статус, поиск и список контактов по группам."""

from __future__ import annotations

from PyQt5.QtCore import QByteArray, QRect, QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter
from PyQt5.QtWidgets import (
    QAction,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QShortcut,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QBoxLayout,
    QVBoxLayout,
    QWidget,
)

from bimoid_gko import theme
from bimoid_gko import protocol as P
from bimoid_gko.widgets import stroke_icon, SiteCredit, app_icon, avatar, short_time, status_dot

OWN_STATUSES = (
    (0, "В сети"),
    (3, "Свободен для чата"),
    (5, "На работе"),
    (4, "Дома"),
    (6, "Обед"),
    (7, "Отошёл"),
    (8, "Недоступен"),
    (9, "Занят"),
    (10, "Не беспокоить"),
    (1, "Невидимый"),
)
STATUS_TITLES = dict(OWN_STATUSES)

ROLE_KIND = Qt.UserRole
ROLE_KEY = Qt.UserRole + 1


class RosterDelegate(QStyledItemDelegate):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app

    def sizeHint(self, option, index):
        if getattr(self.app.roster, "rail", False):
            return QSize(72, 64)
        kind = index.data(ROLE_KIND)
        return QSize(option.rect.width(), 34 if kind == "g" else 60)

    def paint(self, painter: QPainter, option, index):
        kind = index.data(ROLE_KIND)
        rect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        if kind == "g":
            self._paint_group(painter, rect, index)
        else:
            person = self.app.people.get(index.data(ROLE_KEY))
            if person is not None:
                if getattr(self.app.roster, "rail", False):
                    self._paint_rail(painter, rect, person, selected, hovered)
                else:
                    self._paint_contact(painter, rect, person, selected, hovered)
        painter.restore()

    def _paint_group(self, p: QPainter, rect: QRect, index):
        title, count = index.data(ROLE_KEY)
        font = QFont(p.font())
        font.setPointSizeF(8.5)
        font.setBold(True)
        font.setLetterSpacing(QFont.PercentageSpacing, 104)
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        arrow = "▾" if index.data(Qt.UserRole + 2) else "▸"
        p.drawText(rect.adjusted(14, 0, -14, 0), Qt.AlignVCenter | Qt.AlignLeft, f"{arrow}  {title.upper()}")
        p.drawText(rect.adjusted(14, 0, -16, 0), Qt.AlignVCenter | Qt.AlignRight, count)

    def _paint_rail(self, p: QPainter, rect: QRect, person, selected: bool, hovered: bool):
        size = 44
        x = rect.left() + (rect.width() - size) // 2
        y = rect.top() + (rect.height() - size) // 2
        if selected or hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SELECT if selected else theme.HOVER))
            p.drawEllipse(QRectF(x - 4, y - 4, size + 8, size + 8))
        p.drawPixmap(x, y, avatar(person.name, person.account, size, person.status, person.avatar_path()))
        if person.unread:
            text = str(person.unread) if person.unread < 100 else "99+"
            badge = QRectF(x + size - 16, y + size - 16, 18, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(badge)
            font = QFont(p.font())
            font.setPointSizeF(7)
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(badge, Qt.AlignCenter, text)

    def _paint_contact(self, p: QPainter, rect: QRect, person, selected: bool, hovered: bool):
        card = QRectF(rect.adjusted(6, 2, -6, -2))
        if selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.SELECT))
            p.drawRoundedRect(card, 10, 10)
        elif hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.HOVER))
            p.drawRoundedRect(card, 10, 10)
        size = 42
        top = rect.top() + (rect.height() - size) // 2
        p.drawPixmap(rect.left() + 16, top, avatar(person.name, person.account, size, person.status, person.avatar_path()))
        x = rect.left() + 16 + size + 12
        right = rect.right() - 16
        name_font = QFont(p.font())
        name_font.setPointSizeF(10.5)
        name_font.setBold(person.unread > 0)
        name_font.setWeight(QFont.DemiBold if person.unread else QFont.Medium)
        small = QFont(p.font())
        small.setPointSizeF(9)
        stamp = short_time(person.last_time) if person.last_time else ""
        p.setFont(small)
        fm_small = QFontMetrics(small)
        stamp_w = fm_small.horizontalAdvance(stamp) if stamp else 0
        if stamp:
            p.setPen(QColor(theme.ACCENT if person.unread else theme.MUTED))
            p.drawText(QRect(right - stamp_w, rect.top() + 11, stamp_w, 18), Qt.AlignRight | Qt.AlignVCenter, stamp)
        p.setFont(name_font)
        p.setPen(QColor(theme.TEXT if person.status >= 0 or person.unread else "#5D6B78"))
        fm = QFontMetrics(name_font)
        name_w = right - x - stamp_w - 8
        p.drawText(QRect(x, rect.top() + 10, name_w, 20), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(person.name, Qt.ElideRight, name_w))
        draft = (self.app.cfg.get("drafts") or {}).get(f"{person.account}|{person.tid}") or ""
        if person.typing:
            line, color = "печатает…", theme.ACCENT
            small.setBold(True)
        elif draft.strip():
            line, color = "Черновик: " + draft.replace("\n", " ").strip(), theme.ACCENT
            small.setBold(True)
        elif person.auth_reason:
            line, color = "Запрос авторизации", "#B7791F"
        elif person.last_text:
            line, color = ("Вы: " if person.last_mine else "") + person.last_text.replace("\n", " "), theme.MUTED
        else:
            line, color = self.app.status_text(person), theme.MUTED
        badge_w = 0
        if person.unread:
            text = str(person.unread) if person.unread < 100 else "99+"
            badge_w = max(22, fm_small.horizontalAdvance(text) + 12)
            badge = QRectF(right - badge_w, rect.top() + 32, badge_w, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(badge, 10, 10)
            bold = QFont(small)
            bold.setBold(True)
            p.setFont(bold)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(badge, Qt.AlignCenter, text)
        p.setFont(small)
        p.setPen(QColor(color))
        line_w = right - x - (badge_w + 8 if badge_w else 0)
        p.drawText(QRect(x, rect.top() + 32, line_w, 20), Qt.AlignLeft | Qt.AlignVCenter, fm_small.elidedText(line, Qt.ElideRight, line_w))


class RosterWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.collapsed: set = set(app.cfg.get("collapsed", []))
        self.rail = bool(app.cfg.get("roster_rail"))
        self.setWindowTitle("Bimoid")
        self.setWindowIcon(app_icon())
        self.resize(380, 720)
        self.setMinimumSize(320, 480)
        geo = app.cfg.get("roster_geometry")
        if isinstance(geo, str):
            self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))

        root = QWidget()
        self.panel = root
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        head = QFrame()
        head.setObjectName("bar")
        head.setFixedHeight(theme.HEAD_H)
        self.head = head
        head_lay = QHBoxLayout(head)
        self.head_lay = head_lay
        head_lay.setContentsMargins(14, 10, 10, 10)
        head_lay.setSpacing(10)
        self.me_pic = QLabel()
        self.me_pic.setFixedSize(44, 44)
        self.me_pic.setCursor(Qt.PointingHandCursor)
        self.me_pic.setToolTip("Мои данные")
        self.me_pic.mousePressEvent = lambda event: app.open_own() if event.button() == Qt.LeftButton else None
        self.names_box = QWidget()
        names = QVBoxLayout(self.names_box)
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        self.me_name = QLabel("")
        self.me_name.setStyleSheet("font-size: 11.5pt; font-weight: 600;")
        self.status_btn = QToolButton()
        self.status_btn.setObjectName("flat")
        self.status_btn.setPopupMode(QToolButton.InstantPopup)
        self.status_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.status_btn.setStyleSheet(f"QToolButton {{ color: {theme.MUTED}; padding: 2px 4px; text-align: left; }}")
        self.status_menu = QMenu(self)
        for code, title in OWN_STATUSES:
            act = self.status_menu.addAction(status_dot(code), title)
            act.triggered.connect(lambda _c=False, s=code: app.set_status(s))
        self.status_menu.addSeparator()
        self.status_menu.addAction("Подпись статуса…", app.edit_status_text)
        self.status_btn.setMenu(self.status_menu)
        names.addWidget(self.me_name)
        names.addWidget(self.status_btn, 0, Qt.AlignLeft)
        self.fold_btn = QToolButton()
        self.fold_btn.setObjectName("flat")
        self.fold_btn.setText("◀")
        self.fold_btn.setToolTip("Свернуть до кружков")
        self.fold_btn.clicked.connect(lambda: self.set_rail(not self.rail))
        self.menu_btn = QToolButton()
        self.menu_btn.setObjectName("flat")
        self.menu_btn.setText("☰")
        self.menu_btn.setStyleSheet("QToolButton { font-size: 15pt; padding: 4px 10px; }")
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setToolTip("Меню")
        menu = QMenu(self)
        menu.addAction("Новый контакт…", app.add_contact_dialog, QKeySequence("Ctrl+N"))
        menu.addAction("Новая группа…", app.add_group_dialog)
        menu.addAction("Найти пользователя…", app.open_search)
        menu.addAction("Мои данные…", app.open_own)
        menu.addAction("Транспорты…", app.open_transports)
        menu.addSeparator()
        self.offline_action = QAction("Показывать не в сети", self, checkable=True)
        self.offline_action.setChecked(bool(app.cfg.get("show_offline", True)))
        self.offline_action.toggled.connect(self.toggle_offline)
        menu.addAction("Поиск сообщений…", lambda: app.search_messages())
        menu.addAction(self.offline_action)
        menu.addAction("Настройки…", app.open_settings)
        menu.addAction("Проверить обновление…", lambda: app.check_updates(True))
        menu.addAction("О программе", app.open_about)
        menu.addSeparator()
        menu.addAction("Выйти из учётной записи", app.logout)
        menu.addAction("Закрыть Bimoid", app.quit, QKeySequence("Ctrl+Q"))
        self.menu_btn.setMenu(menu)
        head_lay.addWidget(self.me_pic)
        head_lay.addWidget(self.names_box, 1)
        head_lay.addWidget(self.fold_btn, 0, Qt.AlignVCenter)
        head_lay.addWidget(self.menu_btn, 0, Qt.AlignVCenter)
        col.addWidget(head)

        self.banner = QFrame()
        self.banner.setObjectName("offline")
        ban_lay = QHBoxLayout(self.banner)
        ban_lay.setContentsMargins(14, 8, 10, 8)
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        self.banner_btn = QPushButton("Подключиться")
        self.banner_btn.setObjectName("link")
        self.banner_btn.clicked.connect(app.reconnect)
        ban_lay.addWidget(self.banner_text, 1)
        ban_lay.addWidget(self.banner_btn)
        self.banner.hide()
        col.addWidget(self.banner)

        self.search_wrap = QWidget()
        search_wrap = self.search_wrap
        search_wrap.setStyleSheet(f"background: {theme.SURFACE};")
        sw = QHBoxLayout(search_wrap)
        sw.setContentsMargins(12, 10, 12, 6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск контактов")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.schedule())
        self.search.returnPressed.connect(self.open_first)
        sw.addWidget(self.search)
        history = QToolButton()
        self.history_button = history
        history.setObjectName("flat")
        history.setAutoRaise(True)
        history.setCursor(Qt.PointingHandCursor)
        history.setFixedSize(36, 36)
        history.setIconSize(QSize(22, 22))
        history.setToolTip("Поиск по всем сообщениям (Ctrl+Shift+F)")
        history.clicked.connect(lambda: app.search_messages())
        sw.addWidget(history)
        col.addWidget(search_wrap)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.setMouseTracking(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setItemDelegate(RosterDelegate(app, self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context_menu)
        self.tree.itemActivated.connect(self.activated)
        self.tree.itemClicked.connect(self.clicked)
        self.tree.setVerticalScrollMode(QTreeWidget.ScrollPerPixel)
        self.tree.setStyleSheet("QTreeWidget::item { border: none; } QTreeWidget::item:selected { background: transparent; } QTreeWidget::branch { image: none; }")
        col.addWidget(self.tree, 1)

        self.empty = QLabel("Список контактов пуст.\nДобавьте первый контакт через меню ☰.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("muted")
        self.empty.hide()
        col.addWidget(self.empty, 1)

        self.foot = QFrame()
        foot = self.foot
        foot.setObjectName("footer")
        foot_lay = QHBoxLayout(foot)
        foot_lay.setContentsMargins(12, 6, 12, 6)
        self.credit = SiteCredit()
        foot_lay.addWidget(self.credit, 1, Qt.AlignCenter)
        col.addWidget(foot)
        self.restyle()

        QShortcut(QKeySequence("F3"), self).activated.connect(self.search.setFocus)
        QShortcut(QKeySequence("F5"), self).activated.connect(app.open_search)
        QShortcut(QKeySequence("F7"), self).activated.connect(app.open_settings)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self).activated.connect(lambda: app.search_messages())
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(
            lambda: app.search_messages(app.chat.current_key()) if app.joined else app.search_messages()
        )
        QShortcut(QKeySequence("Ctrl+N"), self).activated.connect(app.add_contact_dialog)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(app.quit)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.rebuild)
        self.stage = QWidget()
        self.stage_lay = QVBoxLayout(self.stage)
        self.stage_lay.setContentsMargins(0, 0, 0, 0)
        self.stage_lay.setSpacing(0)
        self.placeholder = QLabel("Выберите контакт слева,\nчтобы открыть переписку.")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setObjectName("muted")
        self.stage_lay.addWidget(self.placeholder)
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(root)
        self.splitter.addWidget(self.stage)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([340, 740])
        root.setMinimumWidth(280)
        self.stage.setMinimumWidth(420)
        self.setCentralWidget(self.splitter)
        self._joined = False
        self.refresh_profile()
        self.set_rail(self.rail, save=False)

    def set_joined(self, joined: bool):
        self._joined = joined
        self.stage.setVisible(joined)
        if joined:
            self.setMaximumWidth(16777215)
            self.setMinimumSize(860 if self.rail else 900, 560)
            self._apply_widths()
            if self.width() < 980:
                self.resize(1100, max(self.height(), 700))
        else:
            self.fit_column()

    def fit_column(self):
        """Отдельное окно списка: узкая колонка, без пустой правой части."""
        self.stage.setVisible(False)
        screen = self.screen()
        avail = screen.availableGeometry() if screen is not None else None
        if self.rail:
            self.setMinimumSize(72, 480)
            self.setMaximumWidth(96)
            height = max(self.height(), 640)
            if avail is not None:
                height = min(height, avail.height() - 24)
            if self.width() > 120:
                self.resize(84, max(480, height))
            return
        self.setMinimumSize(320, 520)
        self.setMaximumWidth(440)
        self.panel.setMinimumWidth(300)
        self.panel.setMaximumWidth(440)
        if self.width() > 480 or self.width() < 300 or self.height() < 480:
            height = max(self.height(), 680)
            if avail is not None:
                height = min(height, avail.height() - 24)
            self.resize(380, max(520, height))

    def restyle(self):
        self.history_button.setIcon(stroke_icon(
            '<circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/>', 22, theme.MUTED))
        self.search.setStyleSheet(
            f"QLineEdit {{ background: {theme.FIELD}; color: {theme.TEXT}; border: 1px solid transparent;"
            f" border-radius: 10px; padding: 8px 12px; }}"
            f"QLineEdit:focus {{ background: {theme.SURFACE}; border-color: {theme.ACCENT}; }}"
        )
        self.search_wrap.setStyleSheet(f"background: {theme.SURFACE};")
        self.status_btn.setStyleSheet(f"QToolButton {{ color: {theme.MUTED}; padding: 2px 4px; text-align: left; }}")
        self.me_name.setStyleSheet(f"font-size: 11.5pt; font-weight: 600; color: {theme.TEXT}; background: transparent;")
        self.credit.refresh()

    def set_rail(self, rail: bool, save: bool = True):
        self.rail = bool(rail)
        self.names_box.setVisible(not self.rail)
        self.search_wrap.setVisible(not self.rail)
        self.foot.setVisible(not self.rail)
        self.fold_btn.setText("▶" if self.rail else "◀")
        self.fold_btn.setToolTip("Развернуть список" if self.rail else "Свернуть до кружков")
        self.banner.setVisible(bool(self.banner_text.text()) and not self.rail)
        if self.rail:
            self.head.setMinimumHeight(0)
            self.head.setMaximumHeight(16777215)
            self.head_lay.setDirection(QBoxLayout.TopToBottom)
            self.head_lay.setContentsMargins(0, 10, 0, 8)
            self.head_lay.setSpacing(6)
            self.me_pic.setAlignment(Qt.AlignCenter)
            self.menu_btn.setFixedSize(44, 36)
            self.fold_btn.setFixedSize(44, 36)
            self.menu_btn.setStyleSheet("QToolButton { padding: 0; font-size: 14pt; }")
            self.fold_btn.setStyleSheet("QToolButton { padding: 0; font-size: 11pt; }")
            for widget in (self.me_pic, self.fold_btn, self.menu_btn):
                self.head_lay.setAlignment(widget, Qt.AlignHCenter)
        else:
            self.head.setFixedHeight(theme.HEAD_H)
            self.head_lay.setDirection(QBoxLayout.LeftToRight)
            self.head_lay.setContentsMargins(14, 10, 10, 10)
            self.head_lay.setSpacing(10)
            self.menu_btn.setStyleSheet("QToolButton { font-size: 15pt; padding: 4px 10px; }")
            self.fold_btn.setStyleSheet("")
            for button in (self.menu_btn, self.fold_btn):
                button.setMinimumSize(0, 0)
                button.setMaximumSize(16777215, 16777215)
            self.head_lay.setAlignment(self.me_pic, Qt.AlignVCenter)
            self.head_lay.setAlignment(self.fold_btn, Qt.AlignVCenter)
            self.head_lay.setAlignment(self.menu_btn, Qt.AlignVCenter)
        self._apply_widths()
        if save:
            self.app.cfg["roster_rail"] = self.rail
            self.app.cfg.save()
        self.schedule()

    def _apply_widths(self):
        if self.rail:
            self.panel.setMinimumWidth(72)
            self.panel.setMaximumWidth(76)
            left = 76
        else:
            self.panel.setMinimumWidth(280)
            self.panel.setMaximumWidth(480)
            left = 340
        if self._joined:
            self.splitter.setSizes([left, max(560, self.width() - left)])

    def take_chat(self, tabs):
        self.placeholder.hide()
        if self.stage_lay.indexOf(tabs) < 0:
            self.stage_lay.addWidget(tabs)
        tabs.show()

    def release_chat(self, tabs):
        self.stage_lay.removeWidget(tabs)
        tabs.setParent(None)
        self.placeholder.show()

    def toggle_offline(self, checked: bool):
        self.app.cfg["show_offline"] = checked
        self.app.cfg.save()
        self.schedule()

    def refresh_profile(self):
        app = self.app
        name = app.nick or app.login or "Bimoid"
        status = app.my_status if app.state == "online" else -1
        self.me_pic.setPixmap(avatar(name, app.login or name, 44, status, app.own_avatar_path()))
        self.me_name.setText(name)
        if app.state == "online":
            self.status_btn.setText(STATUS_TITLES.get(app.my_status, "В сети") + "  ▾")
            desc = (app.cfg.get("status_desc") or "").strip()
            self.status_btn.setToolTip(desc or "Статус")
        elif app.state == "reconnecting":
            self.status_btn.setText("Переподключение…  ▾")
        elif app.state == "connecting":
            self.status_btn.setText("Подключение…  ▾")
        else:
            self.status_btn.setText("Не в сети  ▾")
        self.status_btn.setIcon(status_dot(status))
        self.setWindowIcon(app_icon(app.unread_total(), app.state == "online"))

    def set_banner(self, text: str, button: bool):
        self.banner_text.setText(text)
        self.banner_btn.setVisible(button)
        self.banner.setVisible(bool(text) and not self.rail)

    def schedule(self):
        self.timer.start(40)

    def rebuild(self):
        app = self.app
        query = self.search.text().strip().casefold()
        show_offline = bool(app.cfg.get("show_offline", True)) or bool(query)
        current = None
        item = self.tree.currentItem()
        if item is not None and item.data(0, ROLE_KIND) == "c":
            current = item.data(0, ROLE_KEY)
        scroll = self.tree.verticalScrollBar().value()
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        buckets: dict = {}
        for person in app.people.values():
            if query and query not in person.name.casefold() and query not in person.account.casefold():
                continue
            if not show_offline and person.status < 0 and not person.unread and not person.temporary:
                continue
            gid = "tmp" if person.temporary else int(person.group_id)
            buckets.setdefault(gid, []).append(person)
        order = []
        if "tmp" in buckets:
            order.append("tmp")
        for gid, _name in sorted(app.groups.items(), key=lambda it: it[1].casefold()):
            order.append(gid)
        for gid in buckets:
            if gid not in order:
                order.append(gid)
        restore = None
        total_people = 0
        for gid in order:
            people = buckets.get(gid, [])
            if not people and (query or gid not in app.groups):
                continue
            title = {"tmp": "Не в списке", 0: "Контакты"}.get(gid) or app.groups.get(gid, "Контакты")
            online = sum(1 for p in people if p.status >= 0)
            people.sort(key=lambda p: (-p.unread, p.status < 0, p.name.casefold()))
            if app.cfg.get("recent_first"):
                people.sort(key=lambda p: -p.last_time)
            if self.rail:
                for person in people:
                    child = QTreeWidgetItem()
                    child.setData(0, ROLE_KIND, "c")
                    child.setData(0, ROLE_KEY, person.key())
                    child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                    child.setToolTip(0, person.name)
                    self.tree.addTopLevelItem(child)
                    if person.key() == current:
                        restore = child
                total_people += len(people)
                continue
            node = QTreeWidgetItem()
            node.setData(0, ROLE_KIND, "g")
            node.setData(0, ROLE_KEY, (title, f"{online}/{len(people)}"))
            node.setData(0, Qt.UserRole + 3, gid)
            expanded = query or str(gid) not in self.collapsed
            node.setData(0, Qt.UserRole + 2, bool(expanded))
            node.setFlags(Qt.ItemIsEnabled)
            for person in people:
                child = QTreeWidgetItem()
                child.setData(0, ROLE_KIND, "c")
                child.setData(0, ROLE_KEY, person.key())
                child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                node.addChild(child)
                if person.key() == current:
                    restore = child
            total_people += len(people)
            self.tree.addTopLevelItem(node)
            node.setExpanded(bool(expanded))
        if restore is not None:
            self.tree.setCurrentItem(restore)
        self.tree.verticalScrollBar().setValue(scroll)
        self.tree.setUpdatesEnabled(True)
        has_any = bool(app.people) or bool(app.groups)
        self.empty.setVisible(not has_any and app.state == "online")
        self.tree.setVisible(has_any or app.state != "online")
        self.refresh_profile()

    def repaint_person(self, _key):
        self.tree.viewport().update()

    def clicked(self, item, _col):
        if item.data(0, ROLE_KIND) == "g":
            gid = str(item.data(0, Qt.UserRole + 3))
            if gid in self.collapsed:
                self.collapsed.discard(gid)
            else:
                self.collapsed.add(gid)
            self.app.cfg["collapsed"] = sorted(self.collapsed)
            self.app.cfg.save()
            self.schedule()
            return
        if item.data(0, ROLE_KIND) == "c":
            self.app.open_chat(item.data(0, ROLE_KEY))

    def activated(self, item, _col):
        if item.data(0, ROLE_KIND) == "c":
            self.app.open_chat(item.data(0, ROLE_KEY))

    def open_first(self):
        for i in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(i)
            if node.data(0, ROLE_KIND) == "c":
                self.app.open_chat(node.data(0, ROLE_KEY))
                self.search.clear()
                return
            if node.childCount():
                self.app.open_chat(node.child(0).data(0, ROLE_KEY))
                self.search.clear()
                return

    def context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            menu = QMenu(self)
            menu.addAction("Новый контакт…", self.app.add_contact_dialog)
            menu.addAction("Новая группа…", self.app.add_group_dialog)
            menu.exec_(self.tree.viewport().mapToGlobal(pos))
            return
        if item.data(0, ROLE_KIND) == "g":
            gid = item.data(0, Qt.UserRole + 3)
            if gid in ("tmp", 0) or gid not in self.app.groups:
                return
            menu = QMenu(self)
            menu.addAction("Переименовать группу…", lambda: self.app.rename_group_dialog(gid))
            menu.addAction("Удалить группу", lambda: self.app.delete_group(gid))
            menu.exec_(self.tree.viewport().mapToGlobal(pos))
            return
        key = item.data(0, ROLE_KEY)
        self.tree.setCurrentItem(item)
        self.app.contact_menu(key, self).exec_(self.tree.viewport().mapToGlobal(pos))

    def closeEvent(self, event):
        self.app.save_geometry()
        if self.app.cfg.get("close_to_tray", True) and self.app.tray_available() and not self.app.quitting:
            event.ignore()
            self.hide()
            self.app.hint_tray()
            return
        event.accept()
        self.app.quit()
