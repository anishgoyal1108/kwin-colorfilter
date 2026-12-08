#!/bin/bash
# Rebuild and reinstall the effect against the installed KWin. Run as root.
#
# KWin only loads effect plugins built for its exact version, so after a KWin
# upgrade a stale build is skipped without a word. tools/install-hook.sh makes
# pacman run this after every kwin upgrade.
#
# The checkout is the one this script lives in (or $KWIN_COLORFILTER_SRC); the
# build runs as the user who owns it. Set CMAKE or CMAKE_PREFIX_PATH if cmake
# or extra-cmake-modules are somewhere unusual.
set -uo pipefail

SRC=${KWIN_COLORFILTER_SRC:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)}
OWNER=$(stat -c %U "$SRC")
CMAKE=${CMAKE:-cmake}
PREFIX_ARG=${CMAKE_PREFIX_PATH:+-DCMAKE_PREFIX_PATH=$CMAKE_PREFIX_PATH}

log() {
    echo "kwin-colorfilter: $*"
    logger -t kwin-colorfilter -- "$*" 2>/dev/null || true
}

notify() {
    # Desktop notification in the owner's session, if there is one.
    local uid
    uid=$(id -u "$OWNER")
    [[ -S /run/user/$uid/bus ]] || return 0
    runuser -u "$OWNER" -- env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
        notify-send -a "Color Filter" -i dialog-warning -u critical "$1" "$2" 2>/dev/null || true
}

if command -v pacman >/dev/null 2>&1; then
    KWIN_VER=$(pacman -Q kwin 2>/dev/null | awk '{print $2}')
else
    KWIN_VER=$(kwin_wayland --version 2>/dev/null | awk '{print $2}')
fi

if ! runuser -u "$OWNER" -- bash -c "
    set -e
    rm -rf '$SRC/build'
    '$CMAKE' -S '$SRC' -B '$SRC/build' -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
        -DCMAKE_INSTALL_PREFIX=/usr $PREFIX_ARG -DBUILD_TESTING=OFF >/dev/null
    '$CMAKE' --build '$SRC/build' >/dev/null
" ; then
    log "build FAILED against kwin $KWIN_VER; the effect is unavailable until it builds again"
    notify "Color filter didn't rebuild for KWin $KWIN_VER" \
        "The color filter shortcuts won't work until it's fixed. See: journalctl -t kwin-colorfilter"
    exit 0 # never fail the package transaction
fi

if "$CMAKE" --install "$SRC/build" >/dev/null; then
    log "rebuilt and installed for kwin $KWIN_VER (active after the next login)"
else
    log "install FAILED for kwin $KWIN_VER"
    notify "Color filter install failed for KWin $KWIN_VER" "See: journalctl -t kwin-colorfilter"
fi
exit 0
