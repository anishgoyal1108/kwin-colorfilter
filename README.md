# kwin-colorfilter

A KWin effect for Plasma 6 on Wayland that puts a color filter over the whole screen and fades it in and out from a shortcut. It can make the screen monochrome, sepia or amber, and it can simulate or correct the three kinds of color blindness.

I find color distracting when I read and write, and I wanted a key that takes it away and gives it back. Night Light only warms the screen, and KWin's own color blindness correction has no shortcut, no fade and no simulation, so I wrote this.

![The same window with the filter off, monochrome, sepia and amber](docs/tones.png)

![The same window as seen with deuteranopia, protanopia and tritanopia](docs/simulation.png)

The pictures are what KWin composited for `tools/demo.py`; `tools/screenshots.py` makes them again. The correction profiles are in [docs/correction.png](docs/correction.png).

## Install

It builds against the KWin you have installed (written for 6.8). You need CMake, Ninja, extra-cmake-modules, the KWin development headers and a C++23 compiler. On Arch that is `cmake ninja extra-cmake-modules kwin`.

```sh
git clone https://github.com/anishgoyal1108/kwin-colorfilter
cd kwin-colorfilter
cmake -B build -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX=/usr
cmake --build build
sudo cmake --install build
```

Then turn on **Color Filter** in System Settings > Window Management > Desktop Effects (it is under Accessibility), or:

```sh
kwriteconfig6 --file kwinrc --group Plugins --key colorfilterEnabled true
qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.loadEffect colorfilter
```

KWin only loads effects built for its exact version, so after a KWin upgrade the effect is skipped until you build it again. On Arch-based systems `sudo tools/install-hook.sh` adds a pacman hook that rebuilds it after every `kwin` upgrade and sends a notification if the build fails. A rebuilt effect is picked up at the next login.

`sudo tools/uninstall.sh` removes it.

## Use

| Shortcut | Does |
|---|---|
| Meta+Ctrl+C | filter on / off |
| Meta+Ctrl+. and Meta+Ctrl+, | next / previous profile |
| Meta+Ctrl+= and Meta+Ctrl+- | strength up / down by 10% |

Every profile also has its own unbound action ("Color Filter: Sepia" and so on) under System Settings > Keyboard > Shortcuts > KWin. Changing the profile while the filter is off only changes the selection.

Strength is how much color is removed for the monochrome profiles, the severity for the simulations and the intensity for the corrections. The profile, strength, fade time (400 ms by default) and the on-screen message are in the effect's settings dialog, and the state is kept across logins.

The effect also answers on D-Bus, at `/ColorFilter` on `org.kde.KWin`:

```sh
qdbus6 org.kde.KWin /ColorFilter org.kde.kwin.ColorFilter.setProfileById amber
qdbus6 org.kde.KWin /ColorFilter org.kde.kwin.ColorFilter.setStrength 0.6
qdbus6 org.kde.KWin /ColorFilter org.kde.kwin.ColorFilter.toggle
```

## How it works

Each profile is one 3×3 matrix applied in linear light, between KWin's color management decode and encode, so a fade between any two states is an interpolation between two matrices. While the filter is off no window is redirected and the effect does no work.

- Monochrome, sepia and amber are Rec. 709 luminance re-emitted in a tint.
- The simulations use the matrices from Machado, Oliveira and Fernandes (2009), "A Physiologically-based Model for Simulation of Color Vision Deficiency", interpolated by severity.
- The corrections are the daltonization from KWin's built-in color blindness correction effect, folded into a matrix.

## Tests

`tools/e2e.py` starts a separate KWin on its own D-Bus session with the built effect, shows a window of known colors, drives the effect over D-Bus and through the global shortcuts, and compares what KWin composited with an independent model in `tools/reference.py`. It does not touch the running session. It needs PyQt6, dbus-python, NumPy and Pillow.

```sh
dbus-run-session -- python3 tools/e2e.py
```

`tools/live_check.py` runs a shorter check against the effect loaded in your real session. It takes full-screen screenshots and switches the filter while it runs.

## License

GPL-2.0-or-later, like the KWin effect it is modeled on.
