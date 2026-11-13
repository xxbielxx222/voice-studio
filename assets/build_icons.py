"""Gera logo.png e logo.ico a partir de logo.svg. Rode de novo se mudar o SVG."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

here = Path(__file__).resolve().parent
app = QGuiApplication([])
renderer = QSvgRenderer(str(here / "logo.svg"))
image = QImage(512, 512, QImage.Format_ARGB32)
image.fill(Qt.transparent)
painter = QPainter(image)
renderer.render(painter)
painter.end()
image.save(str(here / "logo.png"))
Image.open(here / "logo.png").save(here / "logo.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
print("ok:", [p.name for p in here.glob("logo.*")])
