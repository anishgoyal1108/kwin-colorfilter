#!/usr/bin/env python3
"""End-to-end test of the colorfilter effect in a nested, isolated KWin.

Run inside its own session bus so the nested KWin never touches the live one:

    dbus-run-session -- python3 tools/e2e.py [--backend virtual|windowed]

It starts kwin_wayland with QT_PLUGIN_PATH pointing at build/bin and an isolated
XDG_CONFIG_HOME, shows a window of known color patches, drives the effect over
D-Bus / kglobalaccel, and checks real composited screenshots against
tools/reference.py.
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

import dbus
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reference as ref  # noqa: E402
from testclient import PATCHES  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEUT = ref.PROFILE_IDS.index("deuteranopia")
SOCKET = "wl-colorfilter-test"
W, H = 1024, 768

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""), flush=True)
    return ok


class Session:
    def __init__(self, backend):
        self.backend = backend
        self.cfg = pathlib.Path(tempfile.mkdtemp(prefix="cf-e2e-cfg-"))
        (self.cfg / "kwinrc").write_text(
            "[Plugins]\ncolorfilterEnabled=true\n\n"
            "[Effect-colorfilter]\nShowOsd=false\n"
        )
        self.env = dict(os.environ)
        self.env.update({
            "XDG_CONFIG_HOME": str(self.cfg),
            "QT_PLUGIN_PATH": f"{ROOT / 'build' / 'bin'}:/usr/lib/qt6/plugins",
            "KWIN_SCREENSHOT_NO_PERMISSION_CHECKS": "1",
            "QT_LOGGING_RULES": "kwin_effect_colorfilter.debug=true",
        })
        self.env.pop("WAYLAND_DISPLAY", None)
        self.env.pop("DISPLAY", None)
        self.kwin = None
        self.clients = []
        self.logfile = open(self.cfg / "kwin.log", "w")
        self.bus = dbus.SessionBus()

    # --- process management -------------------------------------------------
    def start_kwin(self):
        args = ["kwin_wayland", "--socket", SOCKET, "--no-lockscreen",
                "--width", str(W), "--height", str(H)]
        if self.backend == "virtual":
            args.insert(1, "--virtual")
        env = dict(self.env)
        if self.backend == "windowed":
            # Nested window inside the live session (Wayland backend).
            env["WAYLAND_DISPLAY"] = os.environ.get("CF_PARENT_WAYLAND", "wayland-0")
        self.kwin = subprocess.Popen(args, env=env, stdout=self.logfile, stderr=subprocess.STDOUT)
        self.wait_for(lambda: self.has_object(), 20, "KWin + /ColorFilter on bus")

    def stop_kwin(self):
        for c in self.clients:
            c.terminate()
        self.clients.clear()
        if self.kwin:
            self.kwin.terminate()
            try:
                self.kwin.wait(10)
            except subprocess.TimeoutExpired:
                self.kwin.kill()
            self.kwin = None
        time.sleep(0.5)

    def start_client(self):
        env = dict(self.env)
        env["WAYLAND_DISPLAY"] = SOCKET
        env["QT_QPA_PLATFORM"] = "wayland"
        env.pop("XDG_CONFIG_HOME", None)
        env.pop("QT_PLUGIN_PATH", None)
        p = subprocess.Popen([sys.executable, str(ROOT / "tools" / "testclient.py")], env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.clients.append(p)
        return p

    def kwin_alive(self):
        return self.kwin is not None and self.kwin.poll() is None

    # --- D-Bus ----------------------------------------------------------------
    def has_object(self):
        try:
            self.prop("enabled")
            return True
        except dbus.DBusException:
            return False

    def obj(self, path):
        return self.bus.get_object("org.kde.KWin", path)

    def cf(self, method, *args):
        return getattr(dbus.Interface(self.obj("/ColorFilter"), "org.kde.kwin.ColorFilter"), method)(*args)

    def prop(self, name):
        return dbus.Interface(self.obj("/ColorFilter"), "org.freedesktop.DBus.Properties").Get(
            "org.kde.kwin.ColorFilter", name)

    def effects(self, method, *args):
        return getattr(dbus.Interface(self.obj("/Effects"), "org.kde.kwin.Effects"), method)(*args)

    def write_config(self, **entries):
        path = self.cfg / "kwinrc"
        for k, v in entries.items():
            subprocess.run(["kwriteconfig6", "--file", str(path), "--group", "Effect-colorfilter",
                            "--key", k, str(v)], check=True)
        self.effects("reconfigureEffect", "colorfilter")

    def wait_for(self, pred, timeout, what):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if pred():
                    return True
            except dbus.DBusException:
                pass
            time.sleep(0.05)
        raise TimeoutError(f"timed out waiting for {what}")

    def wait_idle(self, timeout=10):
        self.wait_for(lambda: not self.prop("animating"), timeout, "animation to finish")
        time.sleep(0.15)  # let the final frame land

    # --- screenshots ------------------------------------------------------------
    def capture(self):
        r, w = os.pipe()
        try:
            iface = dbus.Interface(self.bus.get_object("org.kde.KWin", "/org/kde/KWin/ScreenShot2"),
                                   "org.kde.KWin.ScreenShot2")
            meta = iface.CaptureWorkspace(dbus.Dictionary({"native-resolution": True}, signature="sv"),
                                          dbus.types.UnixFd(w))
        finally:
            os.close(w)
        with os.fdopen(r, "rb") as f:
            data = f.read()
        width, height, stride, fmt = int(meta["width"]), int(meta["height"]), int(meta["stride"]), int(meta["format"])
        arr = np.frombuffer(data, dtype=np.uint8)[: stride * height].reshape(height, stride)
        arr = arr[:, : width * 4].reshape(height, width, 4)
        # QImage::Format_RGB32 (4) / ARGB32 (5) / ARGB32_Premultiplied (6) are BGRA in memory on LE.
        if fmt in (4, 5, 6):
            rgb = arr[..., [2, 1, 0]]
        elif fmt in (16, 17, 18):  # RGBX8888 / RGBA8888 / RGBA8888_Premultiplied
            rgb = arr[..., :3]
        else:
            raise RuntimeError(f"unhandled QImage format {fmt}")
        return rgb.astype(np.float64)

    def patches(self, img=None):
        img = self.capture() if img is None else img
        h, w = img.shape[:2]
        out = []
        for i in range(len(PATCHES)):
            cx = int((i % 4 + 0.5) * w / 4)
            cy = int((i // 4 + 0.5) * h / 2)
            out.append(img[cy - 15:cy + 15, cx - 15:cx + 15].reshape(-1, 3).mean(axis=0))
        return np.array(out)


def matrix_from(s):
    return np.array([float(x) for x in str(s).split()]).reshape(3, 3)


def max_err(a, b):
    return float(np.max(np.abs(np.asarray(a) - np.asarray(b))))


def run(backend):
    s = Session(backend)
    src = np.array(PATCHES, dtype=np.float64)
    try:
        s.start_kwin()
        check("effect loaded in nested KWin", bool(s.effects("isEffectLoaded", "colorfilter")))
        # Guard against testing the wrong binary: the build must be newer than every
        # source file, and the nested KWin must have mapped the build-tree .so.
        built = ROOT / "build" / "bin" / "kwin" / "effects" / "plugins" / "colorfilter.so"
        sources = [f for d in ("src", "kcm") for f in (ROOT / d).rglob("*") if f.is_file()] + [ROOT / "CMakeLists.txt"]
        newest = max(sources, key=lambda f: f.stat().st_mtime)
        check("build is up to date with sources", built.stat().st_mtime >= newest.stat().st_mtime,
              f"stale vs {newest.relative_to(ROOT)}" if built.stat().st_mtime < newest.stat().st_mtime else "")
        loaded = str(s.prop("pluginPath"))
        check("nested KWin loaded the build-tree plugin", pathlib.Path(loaded).resolve() == built.resolve(),
              f"loaded: {loaded}")
        info = str(dbus.Interface(s.obj("/KWin"), "org.kde.KWin").supportInformation())
        renderer = [l for l in info.splitlines() if "OpenGL renderer string" in l]
        print("   ", renderer[0].strip() if renderer else "renderer: ?")

        s.start_client()
        time.sleep(2.0)

        # 1. matrix parity with independent reference
        worst = 0.0
        for p in range(len(ref.PROFILE_IDS)):
            for st in (0.0, 0.25, 0.5, 0.73, 1.0):
                got = matrix_from(s.cf("profileMatrix", p, st))
                worst = max(worst, max_err(got, ref.profile_matrix(p, st)))
        check(f"C++ matrices == reference ({len(ref.PROFILE_IDS)} profiles x 5 strengths)", worst < 1e-4, f"max |Δ| = {worst:.2e}")

        # 2. off state is pass-through and costs nothing
        off = s.patches()
        check("filter off: pixels unchanged", max_err(off, src) <= 1, f"max Δ = {max_err(off, src):.2f}")
        check("filter off: no windows redirected", int(s.prop("redirectedWindowCount")) == 0)

        # 3. monochrome + transfer-function identification
        s.cf("setProfile", 0)
        s.cf("setStrength", 1.0)
        s.cf("setEnabled", True)
        s.wait_idle()
        mono = s.patches()
        spread = float(np.max(mono.max(axis=1) - mono.min(axis=1)))
        check("monochrome: R=G=B on every patch", spread <= 2, f"max channel spread = {spread:.2f}")
        errs = {tf: max_err(mono, ref.predict_pixels(ref.profile_matrix(0, 1.0), src, tf)) for tf in ref.TRANSFER}
        tf = min(errs, key=errs.get)
        check("monochrome: luminance matches reference", errs[tf] <= 3,
              f"transfer={tf}, max Δ = {errs[tf]:.2f} (other: {errs})")
        check("filter on: all windows redirected", int(s.prop("redirectedWindowCount")) >= 1,
              f"{int(s.prop('redirectedWindowCount'))} windows")

        # 4. every profile at two strengths against reference pixels
        for p, pid in enumerate(ref.PROFILE_IDS):
            for st in (1.0, 0.5):
                s.cf("setProfile", p)
                s.cf("setStrength", st)
                s.wait_idle()
                got = s.patches()
                exp = ref.predict_pixels(ref.profile_matrix(p, st), src, tf)
                check(f"pixels: {pid} @ {int(st * 100)}%", max_err(got, exp) <= 3, f"max Δ = {max_err(got, exp):.2f}")

        # 4b. tinted monochromes: white lands exactly on the tint color, black-free hue is constant
        white = PATCHES.index((255, 255, 255))
        for pid, tint in ref.TINTS.items():
            s.cf("setProfileById", pid)
            s.cf("setStrength", 1.0)
            s.wait_idle()
            got = s.patches()
            check(f"{pid}: white renders as {tint}", max_err(got[white], tint) <= 2, f"got {np.round(got[white]).astype(int).tolist()}")
            # every patch is a scaled version of the same linear tint (single hue)
            lin = ref.gamma22_decode(got / 255.0)
            tl = ref.gamma22_decode(np.array(tint) / 255.0)
            ratios = lin[:, 0] / tl[0]
            pred = np.outer(ratios, tl)
            hue_err = float(np.max(np.abs(ref.gamma22_encode(pred) * 255 - got)))
            check(f"{pid}: all patches share the tint hue", hue_err <= 3, f"max Δ = {hue_err:.2f}")

        # 4c. regression: changing profile while OFF must not leave a stuck animation
        s.cf("setEnabled", False)
        s.wait_idle()
        for pid in ("sepia", "monochrome", "deuteranopia", "monochrome"):
            s.cf("setProfileById", pid)
        time.sleep(0.5)
        check("profile change while off: no stuck animation", not bool(s.prop("animating")))
        s.cf("setEnabled", True)
        s.wait_idle()

        # 5. fade in / fade out are smooth and monotonic
        s.cf("setEnabled", False)
        s.wait_idle()
        s.write_config(FadeDuration=1500)
        s.cf("setProfile", 0)
        s.cf("setStrength", 1.0)

        def red_saturation(img):
            r = s.patches(img)[0]
            return float(r.max() - r.min())

        for direction in (True, False):
            s.cf("setEnabled", direction)
            seq = []
            t0 = time.time()
            while time.time() - t0 < 1.9:
                seq.append(red_saturation(s.capture()))
            s.wait_idle()
            seq.append(red_saturation(s.capture()))
            steps = np.diff(seq) if not direction else -np.diff(seq)
            monotonic = bool(np.all(steps >= -3))
            intermediate = len({round(v) for v in seq if 10 < v < 245})
            label = "fade in" if direction else "fade out"
            check(f"{label}: monotonic saturation ramp", monotonic, f"{len(seq)} frames, first={seq[0]:.0f} last={seq[-1]:.0f}")
            check(f"{label}: has intermediate frames", intermediate >= 3, f"{intermediate} distinct intermediate levels")
        check("after fade out: windows unredirected", int(s.prop("redirectedWindowCount")) == 0)

        # 6. profile crossfade passes through intermediate states
        s.cf("setEnabled", True)
        s.wait_idle()
        a = s.patches()
        s.cf("setProfile", DEUT)
        mids = []
        t0 = time.time()
        while time.time() - t0 < 1.4:
            mids.append(s.patches())
        s.wait_idle()
        b = s.patches()
        between = [m for m in mids if max_err(m, a) > 5 and max_err(m, b) > 5]
        check("profile switch crossfades (mono → deuteranopia)", len(between) >= 2, f"{len(between)} intermediate frames")
        s.write_config(FadeDuration=400)

        # 7. strength stepping and clamping
        s.cf("setStrength", 1.0)
        for _ in range(3):
            s.cf("adjustStrength", -0.1)
        check("strength −10% x3 → 0.70", abs(float(s.prop("strength")) - 0.7) < 1e-6, f"{float(s.prop('strength'))}")
        s.wait_idle()
        check("target matrix follows strength",
              max_err(matrix_from(s.cf("targetMatrix")), ref.profile_matrix(DEUT, 0.7)) < 1e-4)
        for _ in range(6):
            s.cf("adjustStrength", 0.1)
        check("strength clamps at 1.0", abs(float(s.prop("strength")) - 1.0) < 1e-6)
        for _ in range(15):
            s.cf("adjustStrength", -0.1)
        check("strength clamps at 0.0", abs(float(s.prop("strength"))) < 1e-6)
        s.cf("setStrength", 1.0)
        s.wait_idle()

        # 8. global shortcuts (through kglobalaccel, the same path a key press takes)
        comp = dbus.Interface(s.bus.get_object("org.kde.kglobalaccel", "/component/kwin"),
                              "org.kde.kglobalaccel.Component")
        names = [str(n) for n in comp.shortcutNames()]
        wanted = ["ColorFilterToggle", "ColorFilterNextProfile", "ColorFilterPreviousProfile",
                  "ColorFilterStrengthUp", "ColorFilterStrengthDown"] + \
                 [f"ColorFilterProfile-{p}" for p in ref.PROFILE_IDS]
        missing = [n for n in wanted if n not in names]
        check(f"all {len(wanted)} shortcuts registered with kglobalaccel", not missing, f"missing: {missing}" if missing else "")
        kga = dbus.Interface(s.bus.get_object("org.kde.kglobalaccel", "/kglobalaccel"), "org.kde.KGlobalAccel")
        for name, keytext in [("ColorFilterToggle", "Meta+Ctrl+C"), ("ColorFilterNextProfile", "Meta+Ctrl+."),
                              ("ColorFilterPreviousProfile", "Meta+Ctrl+,"), ("ColorFilterStrengthUp", "Meta+Ctrl+="),
                              ("ColorFilterStrengthDown", "Meta+Ctrl+-")]:
            keys = kga.shortcut(["kwin", name, "KWin", ""])
            check(f"default key {keytext} → {name}", len(keys) >= 1, f"keys={list(map(int, keys))}")

        before = bool(s.prop("enabled"))
        comp.invokeShortcut("ColorFilterToggle")
        time.sleep(0.2)
        check("shortcut Toggle flips state", bool(s.prop("enabled")) != before)
        comp.invokeShortcut("ColorFilterToggle")
        time.sleep(0.2)
        p0 = int(s.prop("profile"))
        comp.invokeShortcut("ColorFilterNextProfile")
        time.sleep(0.2)
        check("shortcut Next Profile", int(s.prop("profile")) == (p0 + 1) % len(ref.PROFILE_IDS), f"{p0} → {int(s.prop('profile'))}")
        comp.invokeShortcut("ColorFilterPreviousProfile")
        time.sleep(0.2)
        check("shortcut Previous Profile", int(s.prop("profile")) == p0)
        comp.invokeShortcut("ColorFilterStrengthDown")
        time.sleep(0.2)
        check("shortcut Strength Down", abs(float(s.prop("strength")) - 0.9) < 1e-6)
        comp.invokeShortcut("ColorFilterStrengthUp")
        time.sleep(0.2)
        check("shortcut Strength Up", abs(float(s.prop("strength")) - 1.0) < 1e-6)
        s.cf("setEnabled", False)
        s.wait_idle()
        comp.invokeShortcut("ColorFilterProfile-tritanopia")
        time.sleep(0.2)
        check("per-profile shortcut selects + enables", bool(s.prop("enabled")) and str(s.prop("profileId")) == "tritanopia")
        s.wait_idle()

        # 9. windows opened / closed while active
        n0 = int(s.prop("redirectedWindowCount"))
        extra = s.start_client()
        s.wait_for(lambda: int(s.prop("redirectedWindowCount")) > n0, 10, "new window redirected")
        check("new window while active gets filtered", True, f"{n0} → {int(s.prop('redirectedWindowCount'))}")
        extra.terminate()
        extra.wait()
        s.clients.remove(extra)
        s.wait_for(lambda: int(s.prop("redirectedWindowCount")) == n0, 10, "closed window released")
        check("closed window released", True)

        # 10. persistence across a KWin restart
        s.cf("setProfile", 0)
        s.cf("setStrength", 0.8)
        s.wait_idle()
        s.stop_kwin()
        s.start_kwin()
        s.start_client()
        time.sleep(2.0)
        s.wait_idle()
        check("state persisted across restart",
              bool(s.prop("enabled")) and int(s.prop("profile")) == 0 and abs(float(s.prop("strength")) - 0.8) < 1e-6)
        got = s.patches()
        exp = ref.predict_pixels(ref.profile_matrix(0, 0.8), src, tf)
        check("restored filter rendered after restart (mono 80%)", max_err(got, exp) <= 3, f"max Δ = {max_err(got, exp):.2f}")

        # 11. stress: rapid toggles + window churn mid-animation
        for i in range(30):
            s.cf("toggle")
            if i % 10 == 0:
                c = s.start_client()
            if i % 10 == 5:
                c.terminate()
            time.sleep(0.01)
        s.wait_idle(15)
        alive = s.kwin_alive()
        check("stress: KWin alive after 30 toggles + window churn", alive)
        if alive:
            en = bool(s.prop("enabled"))
            cnt = int(s.prop("redirectedWindowCount"))
            check("stress: state consistent (30 toggles = unchanged)", en is True, f"enabled={en}, redirected={cnt}")
            s.cf("setEnabled", False)
            s.wait_idle()
            check("stress: clean off afterwards", int(s.prop("redirectedWindowCount")) == 0)
            final = s.patches()
            check("stress: final frame is unfiltered", max_err(final, src) <= 1, f"max Δ = {max_err(final, src):.2f}")
    finally:
        s.stop_kwin()
        s.logfile.close()
        log = (s.cfg / "kwin.log").read_text(errors="replace")
        bad = [l for l in log.splitlines()
               if "colorfilter" in l.lower() and any(k in l.lower() for k in ("critical", "warning", "error", "fail"))]
        check("no colorfilter warnings/errors in KWin log", not bad, "\n      ".join(bad[:5]))
        shutil.copy(s.cfg / "kwin.log", ROOT / "build" / "e2e-kwin.log")
        shutil.rmtree(s.cfg, ignore_errors=True)

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["virtual", "windowed"], default="virtual")
    sys.exit(run(ap.parse_args().backend))
