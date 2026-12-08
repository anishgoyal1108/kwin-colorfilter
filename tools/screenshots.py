#!/usr/bin/env python3
"""Regenerate the README images from the built effect.

Starts the same nested, isolated KWin as tools/e2e.py, shows tools/demo.py in
it, switches through the profiles over D-Bus and saves what KWin composited.

    dbus-run-session -- python3 tools/screenshots.py
"""
import pathlib
import shutil
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import e2e  # noqa: E402
import reference as ref  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
e2e.W, e2e.H = 960, 380

NAMES = {
    None: "Off",
    "monochrome": "Monochrome",
    "sepia": "Sepia",
    "amber": "Amber monochrome",
    "deuteranopia": "Deuteranopia (simulated)",
    "protanopia": "Protanopia (simulated)",
    "tritanopia": "Tritanopia (simulated)",
    "deuteranopia-correction": "Deuteranopia correction",
    "protanopia-correction": "Protanopia correction",
    "tritanopia-correction": "Tritanopia correction",
}


def label_font(size):
    for name in ("NotoSans-Regular.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def sheet(frames, columns, tile_w):
    """Contact sheet of (label, image) pairs."""
    tile_h = tile_w * e2e.H // e2e.W
    gap, text_h = 14, 30
    rows = -(-len(frames) // columns)
    out = Image.new("RGB", (columns * tile_w + (columns + 1) * gap, rows * (tile_h + text_h) + (rows + 1) * gap), (18, 18, 20))
    draw = ImageDraw.Draw(out)
    font = label_font(17)
    for i, (label, img) in enumerate(frames):
        x = gap + (i % columns) * (tile_w + gap)
        y = gap + (i // columns) * (tile_h + text_h + gap)
        out.paste(img.resize((tile_w, tile_h), Image.LANCZOS), (x, y))
        draw.text((x + 2, y + tile_h + 5), label, fill=(225, 225, 230), font=font)
    return out


def main():
    OUT.mkdir(exist_ok=True)
    s = e2e.Session("virtual")
    try:
        s.start_kwin()
        env = dict(s.env)
        env["WAYLAND_DISPLAY"] = e2e.SOCKET
        env["QT_QPA_PLATFORM"] = "wayland"
        env.pop("XDG_CONFIG_HOME", None)
        env.pop("QT_PLUGIN_PATH", None)
        s.clients.append(subprocess.Popen([sys.executable, str(ROOT / "tools" / "demo.py"), "--fullscreen"], env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        time.sleep(2.5)
        print("plugin:", s.prop("pluginPath"))

        shots = {}
        s.cf("setEnabled", False)
        s.wait_idle()
        shots[None] = s.capture()
        s.cf("setStrength", 1.0)
        for pid in ref.PROFILE_IDS:
            s.cf("setProfileById", pid)
            s.cf("setEnabled", True)
            s.wait_idle()
            shots[pid] = s.capture()
        s.cf("setEnabled", False)
        s.wait_idle()
    finally:
        s.stop_kwin()
        s.logfile.close()
        shutil.rmtree(s.cfg, ignore_errors=True)

    images = {k: Image.fromarray(v.astype(np.uint8), "RGB") for k, v in shots.items()}
    tones = [(NAMES[k], images[k]) for k in (None, "monochrome", "sepia", "amber")]
    vision = [(NAMES[k], images[k]) for k in (None, "deuteranopia", "protanopia", "tritanopia",
                                              "deuteranopia-correction", "protanopia-correction", "tritanopia-correction")]
    sheet(tones, 2, 620).save(OUT / "tones.png", optimize=True)
    sheet([vision[0]] + vision[1:4], 2, 620).save(OUT / "simulation.png", optimize=True)
    sheet([vision[0]] + vision[4:], 2, 620).save(OUT / "correction.png", optimize=True)
    for name in ("tones.png", "simulation.png", "correction.png"):
        print(name, (OUT / name).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
