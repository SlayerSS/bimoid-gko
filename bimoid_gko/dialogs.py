"""Диалоги: настройки, контакт, сведения, поиск."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from bimoid_gko import __org__, __version__, store
from bimoid_gko.catalog import COUNTRIES, LANGUAGES
from bimoid_gko import theme
from bimoid_gko.widgets import ICON_KINDS, ICON_TITLES, SiteCredit, avatar, preview, wordmark


def buttons_row(dialog: QDialog, ok_text: str = "Сохранить", cancel_text: str = "Отмена") -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    cancel = QPushButton(cancel_text)
    cancel.clicked.connect(dialog.reject)
    ok = QPushButton(ok_text)
    ok.setObjectName("primary")
    ok.setDefault(True)
    ok.clicked.connect(dialog.accept)
    row.addWidget(cancel)
    row.addWidget(ok)
    dialog.ok_button = ok
    return row


def ask_text(parent, title: str, label: str, value: str = "", ok_text: str = "Готово") -> tuple[str, bool]:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(380)
    lay = QVBoxLayout(dialog)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(10)
    cap = QLabel(label)
    cap.setObjectName("muted")
    edit = QLineEdit(value)
    edit.selectAll()
    lay.addWidget(cap)
    lay.addWidget(edit)
    lay.addSpacing(6)
    lay.addLayout(buttons_row(dialog, ok_text))
    edit.setFocus()
    ok = dialog.exec_() == QDialog.Accepted
    return edit.text().strip(), ok


class AddContactDialog(QDialog):
    def __init__(self, parent, groups: dict[int, str], account: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Новый контакт")
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        title = QLabel("Добавить контакт")
        title.setObjectName("h2")
        lay.addWidget(title)
        form = QFormLayout()
        form.setSpacing(10)
        self.account = QLineEdit(account)
        self.account.setPlaceholderText("например, ivanov@gko")
        self.name = QLineEdit()
        self.name.setPlaceholderText("как показывать в списке")
        self.group = QComboBox()
        self.group.addItem("Без группы", 0)
        for gid, name in sorted(groups.items(), key=lambda it: it[1].casefold()):
            self.group.addItem(name, gid)
        self.auth = QCheckBox("Запросить авторизацию")
        self.auth.setChecked(True)
        form.addRow("Учётная запись", self.account)
        form.addRow("Имя", self.name)
        form.addRow("Группа", self.group)
        lay.addLayout(form)
        lay.addWidget(self.auth)
        lay.addSpacing(6)
        lay.addLayout(buttons_row(self, "Добавить"))
        self.account.textChanged.connect(self._check)
        self._check()

    def _check(self):
        self.ok_button.setEnabled(bool(self.account.text().strip()))

    def values(self) -> tuple[str, str, int, bool]:
        account = self.account.text().strip()
        return account, self.name.text().strip() or account, int(self.group.currentData()), self.auth.isChecked()


def _cfg_int(cfg, key: str, default: int) -> int:
    try:
        return int(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


class SettingsDialog(QDialog):
    def __init__(self, parent, cfg: store.Config):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Настройки")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(8)

        def section(text):
            label = QLabel(text)
            label.setObjectName("h2")
            lay.addSpacing(6)
            lay.addWidget(label)

        section("Запуск")
        self.autostart = QCheckBox("Запускать Bimoid при входе в систему")
        self.autostart.setChecked(store.autostart_enabled())
        self.start_hidden = QCheckBox("При автозапуске сворачивать к часам")
        self.start_hidden.setChecked(bool(cfg.get("start_hidden", True)))
        self.autologin = QCheckBox("Входить автоматически")
        self.autologin.setChecked(bool(cfg.get("autologin", True)))
        self.check_updates = QCheckBox("Проверять обновления при запуске")
        self.check_updates.setChecked(bool(cfg.get("check_updates", True)))
        for w in (self.autostart, self.start_hidden, self.autologin, self.check_updates):
            lay.addWidget(w)

        section("Уведомления")
        self.notify = QCheckBox("Всплывающие уведомления о сообщениях")
        self.notify.setChecked(bool(cfg.get("notify", True)))
        self.preview = QCheckBox("Показывать текст сообщения в уведомлении")
        self.preview.setChecked(bool(cfg.get("preview", True)))
        self.sound = QCheckBox("Звук нового сообщения")
        self.sound.setChecked(bool(cfg.get("sound", True)))
        for w in (self.notify, self.preview, self.sound):
            lay.addWidget(w)

        section("Окно")
        self.layout = QComboBox()
        self.layout.addItem("Одно окно, как в Telegram", "joined")
        self.layout.addItem("Отдельные окна списка и переписки", "split")
        current = cfg.get("layout", "joined")
        self.layout.setCurrentIndex(0 if current != "split" else 1)
        self.theme = QComboBox()
        self.theme.addItem("Светлая", "light")
        self.theme.addItem("Тёмная", "dark")
        self.theme.setCurrentIndex(0 if cfg.get("theme", "light") != "dark" else 1)
        self.font = QFontComboBox()
        self.font.setCurrentFont(self.font.currentFont())
        family = cfg.get("font_family") or ""
        if family:
            self.font.setCurrentText(family)
        self.size = QSpinBox()
        self.size.setRange(9, 18)
        self.size.setValue(int(cfg.get("font_size", 10) or 10))
        form = QFormLayout()
        form.addRow("Расположение", self.layout)
        form.addRow("Тема", self.theme)
        form.addRow("Шрифт", self.font)
        form.addRow("Размер", self.size)
        lay.addLayout(form)

        section("Значок программы")
        icons = QHBoxLayout()
        icons.setSpacing(10)
        self.icon_group = QButtonGroup(self)
        self.icon_group.setExclusive(True)
        current_icon = cfg.get("app_icon") or "bubble"
        for kind in ICON_KINDS:
            button = QToolButton()
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setText(ICON_TITLES.get(kind, kind))
            button.setIcon(QIcon(preview(kind, 40)))
            button.setIconSize(QSize(40, 40))
            button.setFixedSize(84, 78)
            button.setChecked(kind == current_icon)
            button.setStyleSheet(
                "QToolButton { border: 2px solid transparent; border-radius: 12px; padding: 4px; color: %s; }"
                "QToolButton:checked { border-color: %s; background: %s; }"
                % (theme.TEXT, theme.ACCENT, theme.SELECT)
            )
            self.icon_group.addButton(button)
            button.setProperty("kind", kind)
            icons.addWidget(button)
        icons.addStretch(1)
        lay.addLayout(icons)
        self._icon_buttons = self.icon_group.buttons()

        section("Файлы")
        self.download = QLineEdit(cfg.get("download_dir") or "")
        self.download.setPlaceholderText("Папка загрузок, по умолчанию «Загрузки/Bimoid»")
        browse = QPushButton("Обзор")
        browse.clicked.connect(self._pick_download)
        path_row = QHBoxLayout()
        path_row.addWidget(self.download, 1)
        path_row.addWidget(browse)
        lay.addLayout(path_row)
        self.ask_save = QCheckBox("Каждый раз спрашивать, куда сохранить")
        self.ask_save.setChecked(bool(cfg.get("ask_save", False)))
        lay.addWidget(self.ask_save)
        files_form = QFormLayout()
        self.keep_months = QSpinBox()
        self.keep_months.setRange(0, 120)
        self.keep_months.setSpecialValueText("не удалять")
        self.keep_months.setValue(_cfg_int(cfg, "file_keep_months", 3))
        self.folder_gb = QSpinBox()
        self.folder_gb.setRange(0, 999)
        self.folder_gb.setSpecialValueText("не предупреждать")
        self.folder_gb.setValue(_cfg_int(cfg, "folder_warn_gb", 5))
        files_form.addRow("Удалять файлы старше, месяцев", self.keep_months)
        files_form.addRow("Сообщать, если папка больше, ГБ", self.folder_gb)
        lay.addLayout(files_form)

        section("Переписка")
        self.enter_sends = QCheckBox("Enter — отправить, Shift+Enter — новая строка")
        self.enter_sends.setChecked(bool(cfg.get("enter_sends", True)))
        self.show_offline = QCheckBox("Показывать контакты не в сети")
        self.show_offline.setChecked(bool(cfg.get("show_offline", True)))
        lay.addWidget(self.enter_sends)
        lay.addWidget(self.show_offline)
        lay.addSpacing(10)
        lay.addLayout(buttons_row(self))

    def apply(self) -> None:
        store.set_autostart(self.autostart.isChecked())
        self.cfg["start_hidden"] = self.start_hidden.isChecked()
        self.cfg["autologin"] = self.autologin.isChecked()
        self.cfg["check_updates"] = self.check_updates.isChecked()
        self.cfg["notify"] = self.notify.isChecked()
        self.cfg["preview"] = self.preview.isChecked()
        self.cfg["sound"] = self.sound.isChecked()
        self.cfg["enter_sends"] = self.enter_sends.isChecked()
        self.cfg["show_offline"] = self.show_offline.isChecked()
        self.cfg["layout"] = self.layout.currentData()
        self.cfg["theme"] = self.theme.currentData()
        self.cfg["font_family"] = self.font.currentFont().family()
        self.cfg["font_size"] = self.size.value()
        chosen = "bubble"
        for button in self._icon_buttons:
            if button.isChecked():
                chosen = button.property("kind") or "bubble"
        self.cfg["app_icon"] = chosen
        self.cfg["download_dir"] = self.download.text().strip()
        self.cfg["ask_save"] = self.ask_save.isChecked()
        self.cfg["file_keep_months"] = self.keep_months.value()
        self.cfg["folder_warn_gb"] = self.folder_gb.value()
        self.cfg.save()

    def _pick_download(self):
        path = QFileDialog.getExistingDirectory(self, "Папка для файлов", self.download.text())
        if path:
            self.download.setText(path)


class InfoDialog(QDialog):
    FIELDS = (
        ("nick", "Псевдоним"), ("first", "Имя"), ("last", "Фамилия"), ("gender", "Пол"),
        ("city", "Город"), ("company", "Организация"), ("department", "Отдел"),
        ("position", "Должность"), ("email", "Почта"), ("phone", "Телефон"), ("about", "О себе"),
    )

    def __init__(self, parent, person, info: dict):
        super().__init__(parent)
        self.setWindowTitle("Сведения о контакте")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(10)
        head = QHBoxLayout()
        pic = QLabel()
        pic.setPixmap(avatar(person.name, person.account, 64, person.status, person.avatar_path()))
        names = QVBoxLayout()
        title = QLabel(person.name)
        title.setObjectName("h2")
        sub = QLabel(person.account)
        sub.setObjectName("muted")
        sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
        names.addWidget(title)
        names.addWidget(sub)
        names.addStretch(1)
        head.addWidget(pic)
        head.addSpacing(10)
        head.addLayout(names, 1)
        lay.addLayout(head)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #DDE4EC;")
        lay.addWidget(line)
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight)
        shown = 0
        for key, label in self.FIELDS:
            value = info.get(key)
            if value:
                text = QLabel(str(value))
                text.setWordWrap(True)
                text.setTextInteractionFlags(Qt.TextSelectableByMouse)
                cap = QLabel(label)
                cap.setObjectName("muted")
                form.addRow(cap, text)
                shown += 1
        born = info.get("birthday") or 0
        if born:
            cap = QLabel("День рождения")
            cap.setObjectName("muted")
            form.addRow(cap, QLabel(datetime.fromtimestamp(born).strftime("%d.%m.%Y")))
            shown += 1
        if person.client:
            cap = QLabel("Клиент")
            cap.setObjectName("muted")
            form.addRow(cap, QLabel(person.client))
            shown += 1
        if not shown:
            empty = QLabel("Пользователь не заполнил анкету")
            empty.setObjectName("muted")
            lay.addWidget(empty)
        lay.addLayout(form)
        lay.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Закрыть")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)


class SearchDialog(QDialog):
    def __init__(self, app):
        super().__init__(app.roster)
        self.app = app
        self.setWindowTitle("Поиск пользователей")
        self.resize(480, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        title = QLabel("Найти пользователя")
        title.setObjectName("h2")
        lay.addWidget(title)
        form = QFormLayout()
        form.setSpacing(8)
        self.account = QLineEdit()
        self.account.setPlaceholderText("например, 3")
        self.nick = QLineEdit()
        self.first = QLineEdit()
        self.last = QLineEdit()
        self.city = QLineEdit()
        self.online = QCheckBox("Только в сети")
        self._fallback = ""
        form.addRow("Учётная запись", self.account)
        form.addRow("Псевдоним", self.nick)
        form.addRow("Имя", self.first)
        form.addRow("Фамилия", self.last)
        form.addRow("Город", self.city)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(self.online)
        row.addStretch(1)
        self.go = QPushButton("Искать")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.setIconSize(QSize(36, 36))
        self.list.itemDoubleClicked.connect(lambda _i: self.add_selected())
        lay.addWidget(self.list, 1)
        bottom = QHBoxLayout()
        self.note = QLabel("Заполните хотя бы одно поле")
        self.note.setObjectName("muted")
        add = QPushButton("Добавить в контакты")
        add.clicked.connect(self.add_selected)
        bottom.addWidget(self.note, 1)
        bottom.addWidget(add)
        lay.addLayout(bottom)
        for edit in (self.account, self.nick, self.first, self.last, self.city):
            edit.returnPressed.connect(self.run)

    def run(self):
        account = self.account.text().strip()
        nick = self.nick.text().strip()
        first = self.first.text().strip()
        last = self.last.text().strip()
        city = self.city.text().strip()
        if not any((account, nick, first, last, city)):
            self.note.setText("Заполните хотя бы одно поле")
            return
        self._fallback = nick if nick and not account else ""
        self.list.clear()
        self.note.setText("Идёт поиск…")
        self.app.session_call("search", account, nick, first, last, city, self.online.isChecked())

    def add_row(self, row: dict):
        title = " ".join(b for b in (row.get("first"), row.get("last")) if b) or row.get("nick") or row.get("account")
        account = row.get("account") or ""
        item = QListWidgetItem(f"{title}\n{account}")
        item.setData(Qt.UserRole, account)
        item.setIcon(QIcon(avatar(title, account, 36)))
        self.list.addItem(item)
        self.note.setText(f"Найдено: {self.list.count()}")

    def finish(self, message: str):
        if message == "Никого не найдено" and self._fallback and not self.list.count():
            account = self._fallback
            self._fallback = ""
            self.note.setText("Ищу по учётной записи…")
            self.app.session_call("search", account, "", "", "", "", self.online.isChecked())
            return
        self._fallback = ""
        if message:
            self.note.setText(message)
        elif not self.list.count():
            self.note.setText("Никого не найдено")

    def add_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        account = item.data(Qt.UserRole)
        if account:
            self.app.add_contact_dialog(account)

    def closeEvent(self, event):
        if self.app.search_dialog is self:
            self.app.search_dialog = None
        super().closeEvent(event)


class AboutDialog(QDialog):
    def __init__(self, parent, on_check=None):
        super().__init__(parent)
        self.setWindowTitle("О программе")
        self.setFixedWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 20)
        lay.setSpacing(6)
        pic = QLabel()
        pic.setPixmap(wordmark(320))
        pic.setAlignment(Qt.AlignCenter)
        title = QLabel(f"Bimoid {__version__}")
        title.setObjectName("h1")
        title.setAlignment(Qt.AlignCenter)
        org = QLabel(f"Мессенджер для {__org__}")
        org.setAlignment(Qt.AlignCenter)
        author = SiteCredit()
        note = QLabel("Распространение разрешено с указанием автора: Slayer.")
        note.setObjectName("small")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignCenter)
        link = QLabel('<a href="https://github.com/SlayerSS/bimoid-gko/releases">Страница релизов</a>')
        link.setObjectName("muted")
        link.setAlignment(Qt.AlignCenter)
        link.setOpenExternalLinks(True)
        for w in (pic, title, org, author):
            lay.addWidget(w)
        lay.addSpacing(10)
        lay.addWidget(note)
        lay.addWidget(link)
        lay.addSpacing(10)
        row = QHBoxLayout()
        if on_check is not None:
            check = QPushButton("Проверить обновление")
            check.clicked.connect(on_check)
            row.addWidget(check)
        row.addStretch(1)
        close = QPushButton("Закрыть")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)


def _combo(mapping: dict, current: int) -> QComboBox:
    box = QComboBox()
    for key, title in mapping.items():
        box.addItem(title, key)
    index = box.findData(int(current or 0))
    box.setCurrentIndex(index if index >= 0 else 0)
    return box


class OwnDialog(QDialog):
    """«Мои данные» — те поля, которые сервер Bimoid реально принимает."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Мои данные")
        self.setMinimumWidth(480)
        self.resize(520, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        form = QFormLayout(body)
        form.setSpacing(8)
        av_box = QHBoxLayout()
        self.av_pic = QLabel()
        self.av_pic.setFixedSize(64, 64)
        av_box.addWidget(self.av_pic)
        av_btns = QVBoxLayout()
        btn_choose = QPushButton("Сменить фото…")
        btn_choose.setCursor(Qt.PointingHandCursor)
        btn_choose.clicked.connect(self.choose_avatar)
        btn_del = QPushButton("Удалить фото")
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(self.delete_avatar)
        av_btns.addWidget(btn_choose)
        av_btns.addWidget(btn_del)
        av_btns.addStretch(1)
        av_box.addSpacing(10)
        av_box.addLayout(av_btns)
        av_box.addStretch(1)
        form.addRow("Фотография", av_box)
        self.nick = QLineEdit()
        self.first = QLineEdit()
        self.last = QLineEdit()
        self.gender = _combo({0: "не указан", 1: "женский", 2: "мужской"}, 0)
        self.birthday = QLineEdit()
        self.birthday.setPlaceholderText("ДД.ММ.ГГГГ")
        self.country = _combo(COUNTRIES, 0)
        self.region = QLineEdit()
        self.city = QLineEdit()
        self.zipcode = QLineEdit()
        self.address = QLineEdit()
        self.language = _combo(LANGUAGES, 0)
        self.language2 = _combo(LANGUAGES, 0)
        self.homepage = QLineEdit()
        self.email = QLineEdit()
        self.interests = QLineEdit()
        self.company = QLineEdit()
        self.department = QLineEdit()
        self.position = QLineEdit()
        self.home = QLineEdit()
        self.work = QLineEdit()
        self.cell = QLineEdit()
        self.fax = QLineEdit()
        self.about = QTextEdit()
        self.about.setFixedHeight(72)
        rows = (
            ("Псевдоним", self.nick), ("Имя", self.first), ("Фамилия", self.last),
            ("Пол", self.gender), ("День рождения", self.birthday),
            ("Страна", self.country), ("Регион", self.region), ("Город", self.city),
            ("Индекс", self.zipcode), ("Адрес", self.address),
            ("Язык", self.language), ("Второй язык", self.language2),
            ("Сайт", self.homepage), ("Почта", self.email), ("Интересы", self.interests),
            ("Организация", self.company), ("Отдел", self.department), ("Должность", self.position),
            ("Домашний", self.home), ("Рабочий", self.work), ("Мобильный", self.cell), ("Факс", self.fax),
            ("О себе", self.about),
        )
        for title, widget in rows:
            form.addRow(title, widget)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        root.addWidget(self.status)
        row = buttons_row(self)
        root.addLayout(row)
        self.refresh_avatar_preview()

    def refresh_avatar_preview(self):
        app = getattr(self.parent(), "app", None)
        login = app.login if app else ""
        name = (self.nick.text() or login or "Я").strip()
        path = app.own_avatar_path() if app else None
        self.av_pic.setPixmap(avatar(name, login, 64, None, path))

    def choose_avatar(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать аватарку", "", "Изображения (*.png *.jpg *.jpeg *.bmp *.webp *.gif)"
        )
        if not path:
            return
        try:
            data = Path(path).read_bytes()
        except OSError:
            return
        app = getattr(self.parent(), "app", None)
        if app and app.set_own_avatar(data):
            self.refresh_avatar_preview()

    def delete_avatar(self):
        app = getattr(self.parent(), "app", None)
        if app and app.delete_own_avatar():
            self.refresh_avatar_preview()

    def fill(self, info: dict):
        self.nick.setText(info.get("nick") or "")
        self.first.setText(info.get("first") or "")
        self.last.setText(info.get("last") or "")
        self._select(self.gender, info.get("gender_code") or 0)
        born = int(info.get("birthday") or 0)
        if born > 0:
            self.birthday.setText(datetime.fromtimestamp(born).strftime("%d.%m.%Y"))
        else:
            self.birthday.clear()
        self._select(self.country, info.get("country") or 0)
        self.region.setText(info.get("region") or "")
        self.city.setText(info.get("city") or "")
        self.zipcode.setText(info.get("zip") or "")
        self.address.setText(info.get("address") or "")
        self._select(self.language, info.get("language") or 0)
        self._select(self.language2, info.get("language2") or 0)
        self.homepage.setText(info.get("homepage") or "")
        self.email.setText(info.get("email") or "")
        self.interests.setText(info.get("interests") or "")
        self.company.setText(info.get("company") or "")
        self.department.setText(info.get("department") or "")
        self.position.setText(info.get("position") or "")
        self.home.setText(info.get("home_phone") or "")
        self.work.setText(info.get("work_phone") or "")
        self.cell.setText(info.get("cell_phone") or "")
        self.fax.setText(info.get("fax") or "")
        self.about.setPlainText(info.get("about") or "")
        self.status.setText("Данные с сервера")
        self.refresh_avatar_preview()

    def values(self) -> dict:
        born = 0
        text = self.birthday.text().strip()
        if text:
            try:
                born = int(datetime.strptime(text, "%d.%m.%Y").timestamp())
            except ValueError:
                born = 0
        return {
            "nick": self.nick.text().strip(),
            "first": self.first.text().strip(),
            "last": self.last.text().strip(),
            "gender": int(self.gender.currentData() or 0),
            "birthday": born,
            "country": int(self.country.currentData() or 0),
            "region": self.region.text().strip(),
            "city": self.city.text().strip(),
            "zip": self.zipcode.text().strip(),
            "address": self.address.text().strip(),
            "language": int(self.language.currentData() or 0),
            "language2": int(self.language2.currentData() or 0),
            "homepage": self.homepage.text().strip(),
            "email": self.email.text().strip(),
            "interests": self.interests.text().strip(),
            "company": self.company.text().strip(),
            "department": self.department.text().strip(),
            "position": self.position.text().strip(),
            "home_phone": self.home.text().strip(),
            "work_phone": self.work.text().strip(),
            "cell_phone": self.cell.text().strip(),
            "fax": self.fax.text().strip(),
            "about": self.about.toPlainText().strip(),
        }

    def accept(self):
        text = self.birthday.text().strip()
        if text:
            try:
                datetime.strptime(text, "%d.%m.%Y")
            except ValueError:
                self.status.setText("Дата в формате ДД.ММ.ГГГГ")
                return
        super().accept()

    @staticmethod
    def _select(box: QComboBox, value) -> None:
        index = box.findData(int(value or 0))
        box.setCurrentIndex(index if index >= 0 else 0)


class TransportDialog(QDialog):
    def __init__(self, parent, item: dict):
        super().__init__(parent)
        self.item = item
        self.setWindowTitle(item.get("name") or "Транспорт")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        form = QFormLayout()
        self.host = QLineEdit(item.get("host") or "")
        self.port = QLineEdit(str(item.get("port") or ""))
        self.account = QLineEdit(item.get("account") or "")
        self.account.setReadOnly(True)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("Учётная запись", self.account)
        form.addRow("Сервер", self.host)
        form.addRow("Порт", self.port)
        form.addRow("Пароль", self.password)
        lay.addLayout(form)
        lay.addLayout(buttons_row(self, "Подключить"))

    def values(self) -> dict:
        try:
            port = int(self.port.text().strip() or 0)
        except ValueError:
            port = 0
        return {"host": self.host.text().strip(), "port": port, "password": self.password.text()}
