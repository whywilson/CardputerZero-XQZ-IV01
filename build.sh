#!/bin/sh
set -eu
cd "$(dirname "$0")"
ROOT=$(cd ../.. && pwd)
LVGL_SYSROOT=${LVGL_SYSROOT:-$ROOT/projects/RFID/build/static_lib}
if [ -f third_party/lvgl/lvgl.h ]; then
    DEFAULT_LVGL_INCLUDE_DIR="$PWD/third_party"
else
    DEFAULT_LVGL_INCLUDE_DIR="$ROOT/SDK/github_source/lvgl/lvgl_9_5"
fi
LVGL_INCLUDE_DIR=${LVGL_INCLUDE_DIR:-$DEFAULT_LVGL_INCLUDE_DIR}
LVGL_CONFIG_HEADER=${LVGL_CONFIG_HEADER:-$PWD/config/lvgl_config.h}
# Reuse only the sibling's matching configuration; never modify its archive.
BUILD_LVGL=0
if [ -z "${LVGL_STATIC_LIBRARY:-}" ]; then
    if [ -f dist/lvgl/liblvgl.a ]; then
        LVGL_STATIC_LIBRARY="$PWD/dist/lvgl/liblvgl.a"
    elif [ -f ../FlipperOneRemote/dist/lvgl/liblvgl.a ] && cmp -s "$LVGL_CONFIG_HEADER" ../FlipperOneRemote/config/lvgl_config.h; then
        LVGL_STATIC_LIBRARY="$PWD/../FlipperOneRemote/dist/lvgl/liblvgl.a"
    else
        LVGL_STATIC_LIBRARY="$PWD/dist/lvgl/liblvgl.a"
        BUILD_LVGL=1
    fi
fi
if [ -z "${CXX:-}" ]; then
    if command -v aarch64-linux-gnu-g++ >/dev/null 2>&1; then
        CXX=aarch64-linux-gnu-g++
    elif [ -x /opt/homebrew/bin/aarch64-linux-gnu-g++ ]; then
        CXX=/opt/homebrew/bin/aarch64-linux-gnu-g++
    else
        echo 'AArch64 GNU C++ compiler missing; set CXX.' >&2
        exit 1
    fi
fi
case "$("$CXX" -dumpmachine)" in
    aarch64*linux*) ;;
    *) echo 'CXX must target AArch64 Linux.' >&2; exit 1 ;;
esac
for prerequisite in "$LVGL_SYSROOT/usr/include/aarch64-linux-gnu" "$LVGL_INCLUDE_DIR/lvgl/lvgl.h" "$LVGL_CONFIG_HEADER"; do
    if [ ! -e "$prerequisite" ]; then
        echo "Missing build prerequisite: $prerequisite" >&2
        exit 1
    fi
done
if [ "$BUILD_LVGL" = 1 ]; then
    export LVGL_SYSROOT LVGL_INCLUDE_DIR LVGL_CONFIG_HEADER CXX
    python3 tools/build_lvgl.py
fi
if [ ! -f "$LVGL_STATIC_LIBRARY" ]; then
    echo "LVGL archive missing: $LVGL_STATIC_LIBRARY" >&2
    exit 1
fi
mkdir -p dist
"$CXX" -O2 -std=c++17 -Wall -Wextra -ffunction-sections -fdata-sections -ffile-prefix-map="$PWD"=. -I"$LVGL_SYSROOT/usr/include/aarch64-linux-gnu" -DLV_CONF_SKIP -include "$LVGL_CONFIG_HEADER" -I"$LVGL_INCLUDE_DIR" --sysroot="$LVGL_SYSROOT" main/main.cpp "$LVGL_STATIC_LIBRARY" -L"$LVGL_SYSROOT/usr/lib/aarch64-linux-gnu" -B"$LVGL_SYSROOT/usr/lib/aarch64-linux-gnu/" -Wl,--gc-sections -Wl,-rpath-link,"$LVGL_SYSROOT/usr/lib/aarch64-linux-gnu" -Wl,-rpath-link,"$LVGL_SYSROOT/lib/aarch64-linux-gnu" -lfreetype -lpng16 -lz -lm -lpthread -o dist/xqz-display
printf 'Built %s/dist/xqz-display\n' "$PWD"
