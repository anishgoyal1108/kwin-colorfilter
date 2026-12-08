#!/bin/bash
# Arch-based systems: rebuild the effect automatically after every kwin upgrade.
# Installs /usr/local/bin/kwin-colorfilter-rebuild (a wrapper that points at this
# checkout) and the pacman hook that runs it. Run as root.
set -euo pipefail

SRC=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
BIN=${BIN_DIR:-/usr/local/bin}
HOOKS=${HOOK_DIR:-/etc/pacman.d/hooks}

install -d "$BIN" "$HOOKS"
cat > "$BIN/kwin-colorfilter-rebuild" <<WRAP
#!/bin/sh
exec env KWIN_COLORFILTER_SRC='$SRC' '$SRC/tools/rebuild.sh' "\$@"
WRAP
chmod 755 "$BIN/kwin-colorfilter-rebuild"
sed "s|^Exec = .*|Exec = $BIN/kwin-colorfilter-rebuild|" "$SRC/tools/kwin-colorfilter.hook" > "$HOOKS/kwin-colorfilter.hook"
echo "Installed $BIN/kwin-colorfilter-rebuild and $HOOKS/kwin-colorfilter.hook"
