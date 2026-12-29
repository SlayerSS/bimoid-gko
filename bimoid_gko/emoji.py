"""Смайлы: картинка современная, собеседнику в штатный Bimoid уходит его текстовый код."""

from __future__ import annotations

import html
from pathlib import Path

from bimoid_gko.widgets import URL_RE

DIR = Path(__file__).resolve().parent / "emoji_png"

# Порядок — Smilies.ini штатного клиента. Картинки — Twemoji (CC-BY 4.0).
PACK = (
    ("001.png", "😊", ":-)", (":)", "=)")),
    ("002.png", "😢", ":-(", (":(", ";(")),
    ("003.png", "😉", ";-)", (";)",)),
    ("004.png", "😛", ":-P", ()),
    ("005.png", "😇", "O:-)", ("O=)",)),
    ("006.png", "😎", "8-)", ()),
    ("007.png", "😄", ":-D", ()),
    ("008.png", "😞", ":-[", ()),
    ("009.png", "😮", "=-O", ()),
    ("010.png", "😘", ":-*", ()),
    ("011.png", "😭", ":'(", ()),
    ("012.png", "🤐", ":-X", (":-x",)),
    ("013.png", "😠", ">:o", ()),
    ("014.png", "😐", ":-|", ()),
    ("015.png", "😕", ":-\\", (":-/",)),
    ("016.png", "😜", "*JOKINGLY*", ()),
    ("017.png", "😈", "]:->", ()),
    ("018.png", "😳", "[:-}", ()),
    ("019.png", "😗", "*KISSED*", ()),
    ("020.png", "😖", ":-!", ()),
    ("021.png", "😫", "*TIRED*", ()),
    ("022.png", "✋", "*STOP*", ()),
    ("023.png", "💋", "*KISSING*", ()),
    ("024.png", "🌹", "@}->--", ()),
    ("025.png", "👍", "*THUMBS_UP*", ("*THUMBS UP*",)),
    ("026.png", "🍺", "*DRINK*", ()),
    ("027.png", "❤️", "*IN_LOVE*", ("*IN LOVE*",)),
    ("028.png", "💣", "@=", ()),
    ("029.png", "🆘", "*HELP*", ()),
    ("030.png", "🤘", "\\m/", ()),
    ("031.png", "🤪", "%)", ()),
    ("032.png", "👌", "*OK*", ()),
    ("033.png", "👋", "*SUP*", ()),
    ("034.png", "🙏", "*SORRY*", ()),
    ("035.png", "👏", "*BRAVO*", ()),
    ("036.png", "🤣", "*ROFL*", ("*LOL*",)),
    ("037.png", "🙇", "*PARDON*", ()),
    ("038.png", "🙅", "*NO*", ()),
    ("039.png", "🤪", "*CRAZY*", ()),
    ("040.png", "🤷", "*DONT_KNOW*", ()),
    ("041.png", "💃", "*DANCE*", ()),
    ("042.png", "🙌", "*YAHOO*", ()),
    ("043.png", "👋", "*HI*", ()),
    ("044.png", "👋", "*BYE*", ()),
    ("045.png", "👍", "*YES*", ()),
    ("046.png", "😁", "*ACUTE*", ()),
    ("047.png", "🧱", "*WALL*", ()),
    ("048.png", "✉️", "*WRITE*", ()),
    ("049.png", "😼", "*SCRATCH*", ()),
    ("050.png", "🤦", "*FACEPALM*", ()),
    ("051.png", "🍿", "*POPCORN*", ()),
    ("052.png", "🙏", "*THANK*", ()),
    ("053.png", "💪", "*TRAINING*", ()),
    ("054.png", "😔", "*SIGH*", ()),
    ("055.png", "🥰", "*TENDER*", ()),
    ("056.png", "😂", "*HYSTERIC*", ()),
)

_ALIASES: list[tuple[str, str]] = []
for filename, glyph, canon, extra in PACK:
    _ALIASES.append((canon, filename))
    _ALIASES.append((glyph, filename))
    for alias in extra:
        _ALIASES.append((alias, filename))
_ALIASES.sort(key=lambda item: len(item[0]), reverse=True)


def picker() -> list[tuple[str, str]]:
    """Картинка и код, который уходит собеседнику."""
    return [(filename, canon) for filename, _glyph, canon, _extra in PACK]


def path_for(filename: str) -> Path:
    return DIR / filename


_BY_FILE = {filename: canon for filename, _glyph, canon, _extra in PACK}


def code_for(filename: str) -> str:
    return _BY_FILE.get(filename, "")


def file_for_code(code: str) -> str:
    for filename, canon in picker():
        if canon == code:
            return filename
    return ""


def code_from_name(name: str) -> str:
    for filename, canon in _BY_FILE.items():
        if filename in (name or ""):
            return canon
    return ""


def walk(text: str) -> list[tuple]:
    """Текст и смайлы по порядку: ('text', строка) или ('smile', код, файл)."""
    out: list[tuple] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            out.append(("text", "".join(buf)))
            buf.clear()

    i = 0
    raw = text or ""
    n = len(raw)
    while i < n:
        url = URL_RE.match(raw, i)
        if url and url.start() == i:
            buf.append(url.group(0))
            i = url.end()
            continue
        hit = None
        for alias, filename in _ALIASES:
            if raw.startswith(alias, i):
                hit = (alias, filename)
                break
        if hit:
            flush()
            out.append(("smile", code_for(hit[1]) or hit[0], hit[1]))
            i += len(hit[0])
            continue
        buf.append(raw[i])
        i += 1
    flush()
    return out


def lone_files(text: str) -> list[str]:
    """Файлы смайлов, если в сообщении нет другого текста. Иначе пустой список."""
    files: list[str] = []
    for kind, *rest in walk(text):
        if kind == "smile":
            files.append(rest[1])
            continue
        if rest and str(rest[0]).strip():
            return []
    return files


def _img(filename: str, size: int) -> str:
    path = path_for(filename)
    if not path.is_file():
        return ""
    return f'<img src="{path.as_uri()}" width="{size}" height="{size}"/>'


def render(text: str, size: int = 18, smiles: bool = True) -> str:
    """Текст сообщения в HTML: ссылки кликабельны, смайлы в строке мелкие."""
    parts: list[str] = []
    i = 0
    n = len(text or "")
    while i < n:
        url = URL_RE.match(text, i)
        if url and url.start() == i:
            raw = url.group(0)
            href = raw if raw.lower().startswith("http") else "http://" + raw
            parts.append(f'<a href="{html.escape(href, quote=True)}">{html.escape(raw)}</a>')
            i = url.end()
            continue
        hit = None
        for alias, filename in (_ALIASES if smiles else ()):
            if text.startswith(alias, i):
                hit = (alias, filename)
                break
        if hit:
            parts.append(_img(hit[1], size) or html.escape(hit[0]))
            i += len(hit[0])
            continue
        parts.append(html.escape(text[i]))
        i += 1
    return "".join(parts).replace("\n", "<br>")
