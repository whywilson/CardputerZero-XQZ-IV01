#!/bin/sh
# Run on CardputerZero after building or downloading the Debian package.
set -eu
cd "$(dirname "$0")"
PACKAGE=${1:-dist/xqz-iv01_0.1.0_arm64.deb}
[ -f "$PACKAGE" ] || { echo "Package not found: $PACKAGE" >&2; exit 1; }
case "$PACKAGE" in /*|./*|../*) ;; *) PACKAGE=./$PACKAGE ;; esac
if [ "$(id -u)" = 0 ]; then
    exec apt install "$PACKAGE"
fi
exec sudo apt install "$PACKAGE"
