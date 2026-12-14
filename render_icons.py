"""Рисует значок «Сообщение» в PNG для меню и рабочего стола."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent
renderer = QSvgRenderer(str(ROOT / "bimoid-gko.svg"))
if not renderer.isValid():
    raise SystemExit("bimoid-gko.svg не читается")

out = ROOT / "icons"
out.mkdir(exist_ok=True)
for size in (16, 22, 24, 32, 48, 64, 128, 256):
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    image.save(str(out / f"{size}.png"), "PNG")
print("icons", out)
