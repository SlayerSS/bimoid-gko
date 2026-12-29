"""Собирает deb для Astra Linux и Debian из того же дерева, что и rpm."""

from __future__ import annotations

import gzip
import io
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "0.99-3"
OUT = ROOT / "dist" / f"bimoid-gko_{VERSION}_all.deb"

CONTROL = f"""Package: bimoid-gko
Version: {VERSION}
Section: net
Priority: optional
Architecture: all
Depends: python3, python3-pyqt5, python3-pyqt5.qtsvg
Recommends: python3-xlib, libxss1
Maintainer: SlayerSS
Homepage: https://it.nojabrsk.info/
Description: Клиент Bimoid для Red OS и Astra Linux
 Автор: Slayer.
 Переписка, файлы, снимок экрана, история и автозапуск.
 Протокол OBIMP.
"""

POSTINST = """#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
    gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
    /usr/lib/bimoid-gko/desktop-shortcut.sh install >/dev/null 2>&1 || true
fi
"""

PRERM = """#!/bin/sh
set -e
if [ "$1" = "remove" ]; then
    /usr/lib/bimoid-gko/desktop-shortcut.sh remove >/dev/null 2>&1 || true
fi
"""


def _tar_bytes(members: list[tuple[str, bytes, int]]) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, data, mode in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            info.mtime = int(time.time())
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            tar.addfile(info, io.BytesIO(data))
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0) as gz:
        gz.write(raw.getvalue())
    return compressed.getvalue()


def _member(name: str, data: bytes) -> bytes:
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{0o100644:<8o}{len(data):<10}`\n"
    if len(header.encode("ascii")) != 60:
        raise RuntimeError(f"заголовок ar сломан: {name}")
    pad = b"\n" if len(data) % 2 else b""
    return header.encode("ascii") + data + pad


def _data_members() -> list[tuple[str, bytes, int]]:
    items: list[tuple[str, bytes, int]] = []

    def add(src: Path, dest: str, mode: int) -> None:
        items.append((dest, src.read_bytes(), mode))

    lib = "./usr/lib/bimoid-gko"
    for path in sorted((ROOT / "bimoid_gko").rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        rel = path.relative_to(ROOT / "bimoid_gko").as_posix()
        add(path, f"{lib}/bimoid_gko/{rel}", 0o644)
    add(ROOT / "desktop-shortcut.sh", f"{lib}/desktop-shortcut.sh", 0o755)
    add(ROOT / "bin" / "bimoid-gko", "./usr/bin/bimoid-gko", 0o755)
    add(ROOT / "bimoid-gko.desktop", "./usr/share/applications/bimoid-gko.desktop", 0o644)
    add(ROOT / "bimoid-gko.svg", "./usr/share/icons/hicolor/scalable/apps/bimoid-gko.svg", 0o644)
    add(ROOT / "bimoid-gko.svg", "./usr/share/icons/hicolor/scalable/apps/bimoid-gko-yanao.svg", 0o644)
    for size in (16, 22, 24, 32, 48, 64, 128, 256):
        icon = ROOT / "icons" / f"{size}.png"
        if not icon.is_file():
            raise SystemExit(f"нет значка {icon}, сначала запустите render_icons.py")
        add(icon, f"./usr/share/icons/hicolor/{size}x{size}/apps/bimoid-gko.png", 0o644)
    add(ROOT / "bimoid-gko-autostart.desktop", "./etc/xdg/autostart/bimoid-gko.desktop", 0o644)
    add(ROOT / "README.txt", "./usr/share/doc/bimoid-gko/README.txt", 0o644)
    add(ROOT / "LICENSE", "./usr/share/doc/bimoid-gko/copyright", 0o644)
    return items


def main() -> None:
    control = _tar_bytes(
        [
            ("./control", CONTROL.encode("utf-8"), 0o644),
            ("./postinst", POSTINST.encode("utf-8"), 0o755),
            ("./prerm", PRERM.encode("utf-8"), 0o755),
        ]
    )
    data = _tar_bytes(_data_members())
    body = b"!<arch>\n"
    body += _member("debian-binary", b"2.0\n")
    body += _member("control.tar.gz", control)
    body += _member("data.tar.gz", data)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(body)
    print(OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
