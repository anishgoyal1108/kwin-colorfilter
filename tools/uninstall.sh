#!/bin/bash
# Remove everything the install put outside this checkout. Run as root.
set -u
SRC=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
U=${SUDO_USER:-$(logname 2>/dev/null || echo root)}

if [ "$U" != root ] && [ -S "/run/user/$(id -u "$U")/bus" ]; then
    as_user() { runuser -u "$U" -- env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u "$U")/bus" "$@"; }
    as_user qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.unloadEffect colorfilter 2>/dev/null
    as_user kwriteconfig6 --file kwinrc --group Plugins --key colorfilterEnabled --delete
    as_user kwriteconfig6 --file kwinrc --group Effect-colorfilter --key Enabled --delete
fi

# cmake records what it installed; fall back to the usual plugin directory.
if [ -f "$SRC/build/install_manifest.txt" ]; then
    while IFS= read -r f; do [ -n "$f" ] && rm -fv "$f"; done < "$SRC/build/install_manifest.txt"
else
    rm -fv /usr/lib/qt6/plugins/kwin/effects/plugins/colorfilter.so \
           /usr/lib/qt6/plugins/kwin/effects/configs/kwin_colorfilter_config.so
fi
rm -fv /etc/pacman.d/hooks/kwin-colorfilter.hook /usr/local/bin/kwin-colorfilter-rebuild
echo "Done. The [Effect-colorfilter] group in ~/.config/kwinrc and this checkout are left for you to delete."
