#!/usr/bin/env python3
"""Fullscreen window of known color patches for end-to-end screenshot checks.

Patch layout: 4 columns x 2 rows, colors in PATCHES order (row-major).
"""
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

PATCHES = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255),
    (128, 128, 128), (255, 128, 0), (0, 128, 128), (128, 0, 255),
]


class Patches(QWidget):
    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width() / 4, self.height() / 2
        for i, (r, g, b) in enumerate(PATCHES):
            col, row = i % 4, i // 4
            p.fillRect(int(col * w), int(row * h), int(w) + 1, int(h) + 1, QColor(r, g, b))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("colorfilter-testclient")
    w = Patches()
    w.setWindowTitle("colorfilter-testclient")
    w.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    w.showFullScreen()
    sys.exit(app.exec())
