#!/usr/bin/env python3
"""Live-session verification: drives the loaded effect over D-Bus and checks real
Spectacle screenshots of the actual screen. Leaves the filter OFF at the end."""
import pathlib, subprocess, sys, tempfile, time
import dbus
import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reference as ref  # noqa: E402

bus = dbus.SessionBus()
cfobj = bus.get_object("org.kde.KWin", "/ColorFilter")
cf = dbus.Interface(cfobj, "org.kde.kwin.ColorFilter")
props = dbus.Interface(cfobj, "org.freedesktop.DBus.Properties")
prop = lambda n: props.Get("org.kde.kwin.ColorFilter", n)
effects = dbus.Interface(bus.get_object("org.kde.KWin", "/Effects"), "org.kde.kwin.Effects")
tmp = pathlib.Path(tempfile.mkdtemp(prefix="cf-live-"))
results = []

def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  — {detail}" if detail else ""), flush=True)

def idle(timeout=10):
    end = time.time() + timeout
    while prop("animating"):
        if time.time() > end:
            raise SystemExit("FAIL: animation never finished (stuck-animation bug: is the live build current?)")
        time.sleep(0.05)
    time.sleep(0.3)

def shot(name):
    out = tmp / f"{name}.png"
    subprocess.run(["spectacle", "-b", "-n", "-f", "-o", str(out)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return np.asarray(Image.open(out).convert("RGB")).astype(np.float64), out

def chroma(img):
    return img.max(axis=2) - img.min(axis=2)

check("effect loaded in live KWin", bool(effects.isEffectLoaded("colorfilter")))
ids = [str(i) for i in cf.profileIds()]
check("live KWin runs the current build (all profiles present)", ids == ref.PROFILE_IDS,
      f"live has {len(ids)} profiles, source has {len(ref.PROFILE_IDS)} — log out/in after installing")
if ids != ref.PROFILE_IDS:
    sys.exit(1)
cf.setEnabled(False); idle()
base, _ = shot("0-off")
check("off: no windows redirected (zero cost)", int(prop("redirectedWindowCount")) == 0)
eprops = dbus.Interface(bus.get_object("org.kde.KWin", "/Effects"), "org.freedesktop.DBus.Properties")
active = [str(e) for e in eprops.Get("org.kde.kwin.Effects", "activeEffects")]
check("off: colorfilter not in KWin's active (painting) effects", "colorfilter" not in active, f"active={active}")
base_chroma = float(np.percentile(chroma(base), 99))
print(f"    screen colourfulness (99th pct chroma) with filter off: {base_chroma:.0f}")

cf.setProfileById("monochrome"); cf.setStrength(1.0); cf.setEnabled(True); idle()
mono, monop = shot("1-monochrome")
c = chroma(mono)
check("monochrome: whole real screen is grey",
      float(np.percentile(c, 99.9)) <= 3, f"99.9th pct chroma = {np.percentile(c, 99.9):.1f} (max {c.max():.0f}, likely the cursor)")
check("monochrome: every window redirected", int(prop("redirectedWindowCount")) > 0, f"{int(prop('redirectedWindowCount'))} windows")

# Compare filtered frames with the reference applied to the OFF frame, on pixels
# that did not change between the OFF frames bracketing them (live screens have
# clocks, terminals, cursors that move between captures).
frames = {}
for pid in ("deuteranopia", "sepia", "amber"):
    cf.setProfileById(pid); idle()
    frames[pid], _ = shot(f"2-{pid}")
cf.setProfileById("monochrome"); idle()   # restore the default profile while still on
cf.setEnabled(False); idle()
after, _ = shot("3-off-again")
stable = np.abs(base - after).max(axis=2) <= 2
for pid, img in frames.items():
    pred = ref.predict_pixels(ref.profile_matrix(ref.PROFILE_IDS.index(pid), 1.0),
                              base.reshape(-1, 3), "gamma22").reshape(base.shape)
    err = np.abs(img - pred).max(axis=2)[stable]
    check(f"{pid}: real screen matches reference model (stable pixels)",
          float(np.percentile(err, 99.9)) <= 3,
          f"{100 * stable.mean():.0f}% stable; median |Δ| {np.median(err):.2f}, "
          f"p99 {np.percentile(err, 99):.2f}, p99.9 {np.percentile(err, 99.9):.2f}")

check("off again: no windows redirected", int(prop("redirectedWindowCount")) == 0)
check("filter left OFF", not bool(prop("enabled")))
print(f"\nscreenshots in {tmp}")
print(f"{sum(results)}/{len(results)} live checks passed")
sys.exit(0 if all(results) else 1)
