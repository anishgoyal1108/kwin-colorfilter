#!/usr/bin/env python3
"""A window with enough color in it to see what each filter profile does.

Run it, then press the shortcuts (Meta+Ctrl+C toggles, Meta+Ctrl+. / , change
profile). tools/screenshots.py uses the same window for the README images.

    python3 tools/demo.py [--fullscreen]
"""
import math
import random
import sys

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QConicalGradient, QFont, QPainter, QPainterPath, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

BG = QColor(30, 30, 34)
FG = QColor(225, 225, 230)

SWATCHES = [
    ("Red", (220, 50, 47)), ("Orange", (245, 130, 32)), ("Yellow", (240, 200, 40)), ("Green", (60, 170, 80)),
    ("Teal", (30, 160, 150)), ("Blue", (50, 110, 220)), ("Purple", (140, 80, 200)), ("Pink", (230, 90, 150)),
]
STATUS = [("Passed", (60, 170, 80)), ("Warning", (240, 180, 40)), ("Failed", (220, 50, 47))]
BARS = [(0.55, (220, 50, 47)), (0.80, (60, 170, 80)), (0.40, (50, 110, 220)), (0.65, (245, 130, 32)), (0.30, (140, 80, 200))]

# Dot plate: figure and ground differ mostly along the red-green axis.
FIGURE = [(226, 120, 70), (236, 140, 90), (214, 104, 60)]
GROUND = [(122, 150, 70), (140, 164, 84), (104, 136, 62)]


def plate_dots(seed=7, count=900):
    """Non-overlapping dots in the unit disc, as (x, y, r), deterministic."""
    rng = random.Random(seed)
    dots = []
    tries = 0
    while len(dots) < count and tries < 60000:
        tries += 1
        r = rng.choice((0.018, 0.024, 0.032, 0.040))
        x, y = rng.uniform(-1, 1), rng.uniform(-1, 1)
        if math.hypot(x, y) + r > 1:
            continue
        if any(math.hypot(x - a, y - b) < r + c + 0.004 for a, b, c in dots):
            continue
        dots.append((x, y, r))
    return dots


class Demo(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Color Filter demo")
        self.resize(960, 540)
        self.dots = plate_dots()
        self.rng = random.Random(11)
        self.dot_shade = [self.rng.randrange(3) for _ in self.dots]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), BG)
        w, h = self.width(), self.height()
        pad = h * 0.07
        size = min(h - 2 * pad, (w - 4 * pad) / 3)
        top = (h - size) / 2

        self.wheel(p, QRectF(pad, top, size, size))
        self.plate(p, QRectF(2 * pad + size, top, size, size))
        self.panel(p, QRectF(3 * pad + 2 * size, top, w - 4 * pad - 2 * size, size))

    def wheel(self, p, rect):
        hue = QConicalGradient(rect.center(), 0)
        for i in range(13):
            hue.setColorAt(i / 12, QColor.fromHsvF((i / 12) % 1.0, 1.0, 1.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hue)
        p.drawEllipse(rect)
        white = QRadialGradient(rect.center(), rect.width() / 2)
        white.setColorAt(0.0, QColor(255, 255, 255, 255))
        white.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(white)
        p.drawEllipse(rect)

    def plate(self, p, rect):
        radius = rect.width() / 2
        c = rect.center()
        glyph = QPainterPath()
        font = QFont("sans-serif")
        font.setPixelSize(int(radius * 1.25))
        font.setBold(True)
        glyph.addText(0, 0, font, "5")
        box = glyph.boundingRect()
        glyph.translate(c.x() - box.center().x(), c.y() - box.center().y())
        p.setPen(Qt.PenStyle.NoPen)
        for (x, y, r), shade in zip(self.dots, self.dot_shade):
            pt = QPointF(c.x() + x * radius, c.y() + y * radius)
            palette = FIGURE if glyph.contains(pt) else GROUND
            p.setBrush(QColor(*palette[shade]))
            p.drawEllipse(pt, r * radius, r * radius)

    def panel(self, p, rect):
        font = QFont("sans-serif")
        font.setPixelSize(max(10, int(rect.height() * 0.042)))
        p.setFont(font)
        row = rect.height() * 0.075
        chip = row * 0.72
        y = rect.top()
        col_w = rect.width() / 2
        for i, (name, rgb) in enumerate(SWATCHES):
            x = rect.left() + (i % 2) * col_w
            yy = y + (i // 2) * row
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*rgb))
            p.drawRoundedRect(QRectF(x, yy, chip, chip), 3, 3)
            p.setPen(FG)
            p.drawText(QRectF(x + chip * 1.4, yy, col_w - chip * 1.4, chip), Qt.AlignmentFlag.AlignVCenter, name)
        y += 4.6 * row
        for i, (label, rgb) in enumerate(STATUS):
            p.setPen(QColor(*rgb))
            p.drawText(QRectF(rect.left() + i * rect.width() / 3, y, rect.width() / 3, row),
                       Qt.AlignmentFlag.AlignVCenter, "● " + label)
        y += 1.6 * row
        chart = QRectF(rect.left(), y, rect.width(), rect.bottom() - y)
        bar_w = chart.width() / (len(BARS) * 1.5)
        p.setPen(Qt.PenStyle.NoPen)
        for i, (value, rgb) in enumerate(BARS):
            p.setBrush(QColor(*rgb))
            bh = chart.height() * value
            p.drawRect(QRectF(chart.left() + i * bar_w * 1.5, chart.bottom() - bh, bar_w, bh))
        p.setPen(QColor(110, 110, 120))
        p.drawLine(chart.bottomLeft(), chart.bottomRight())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("colorfilter-demo")
    win = Demo()
    if "--fullscreen" in sys.argv:
        win.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        win.showFullScreen()
    else:
        win.show()
    sys.exit(app.exec())
