"""Русские подписи стандартных окон Qt: меню правки, кнопки, выбор файла."""

from __future__ import annotations

from PyQt5.QtCore import QLibraryInfo, QTranslator
from PyQt5.QtWidgets import QApplication

_EDIT = {
    "&Undo": "&Отменить",
    "&Redo": "&Повторить",
    "Cu&t": "&Вырезать",
    "&Copy": "&Копировать",
    "&Paste": "Вст&авить",
    "Delete": "Удалить",
    "Select All": "Выделить &всё",
}

_BUTTONS = {
    "OK": "ОК",
    "Save": "&Сохранить",
    "Open": "&Открыть",
    "&Yes": "&Да",
    "&No": "&Нет",
    "Close": "Закрыть",
    "Cancel": "Отмена",
    "&Save": "&Сохранить",
    "&Open": "&Открыть",
    "Yes": "Да",
    "No": "Нет",
}

_FILE = {
    "Look in:": "Искать в:",
    "Back": "Назад",
    "Go back": "Перейти назад",
    "Forward": "Вперёд",
    "Go forward": "Перейти вперёд",
    "Parent Directory": "На уровень вверх",
    "Go to the parent directory": "Перейти на уровень вверх",
    "Create New Folder": "Создать папку",
    "Create a New Folder": "Создать новую папку",
    "List View": "Список",
    "Change to list view mode": "Показать списком",
    "Detail View": "Таблица",
    "Change to detail view mode": "Показать таблицей",
    "Sidebar": "Боковая панель",
    "List of places and bookmarks": "Места и закладки",
    "Files": "Файлы",
    "Files of type:": "&Тип файлов:",
    "Drive": "Диск",
    "Folder": "Папка",
    "Open": "Открыть",
    "Save": "Сохранить",
    "Save As": "Сохранить как",
    "File &name:": "&Имя файла:",
    "Directory:": "Папка:",
    "&Open": "&Открыть",
    "&Save": "&Сохранить",
    "Cancel": "Отмена",
    "All Files (*)": "Все файлы (*)",
    "Show ": "Показать ",
    "&Rename": "&Переименовать",
    "&Delete": "&Удалить",
    "Show &hidden files": "Показать &скрытые файлы",
    "&New Folder": "&Новая папка",
    "Find Directory": "Выбор папки",
}

_MODEL = {
    "Computer": "Компьютер",
    "Name": "Имя",
    "Size": "Размер",
    "Type": "Тип",
    "Date Modified": "Дата изменения",
}

_PHRASES = {}
for _ctx, _table in (
    ("QWidgetTextControl", _EDIT),
    ("QLineEdit", _EDIT),
    ("QPlatformTheme", _BUTTONS),
    ("QFileDialog", _FILE),
    ("QFileSystemModel", _MODEL),
):
    for _src, _dst in _table.items():
        _PHRASES[(_ctx, _src)] = _dst


class _Fallback(QTranslator):
    def translate(self, context, source, disambiguation=None, n=-1):
        hit = _PHRASES.get((context or "", source or ""))
        return hit if hit else None


class _Polish(QTranslator):
    """Штатный перевод Qt оставляет кнопку «OK» латиницей."""

    def translate(self, context, source, disambiguation=None, n=-1):
        if source == "OK":
            return "ОК"
        return None


def install(app: QApplication) -> None:
    """Сначала запасной словарь, поверх него — штатный перевод Qt, если он установлен."""
    holders = getattr(app, "_ru_translators", None)
    if holders is None:
        holders = []
        app._ru_translators = holders
    fallback = _Fallback(app)
    app.installTranslator(fallback)
    holders.append(fallback)
    path = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
    for name in ("qtbase_ru", "qt_ru"):
        official = QTranslator(app)
        if official.load(name, path):
            app.installTranslator(official)
            holders.append(official)
    polish = _Polish(app)
    app.installTranslator(polish)
    holders.append(polish)
