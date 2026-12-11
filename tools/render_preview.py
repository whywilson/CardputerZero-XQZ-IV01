#!/usr/bin/env python3
"""Render generated 320x170 previews of the actual shared LVGL 9.5 UI.

From the project directory: python3 tools/render_preview.py
Uses vendored LVGL (or the local SDK fallback) and host clang; no device, Docker,
downloads, or Python packages. Override --lvgl with the directory containing
LVGL's lvgl.h.
The temporary build is isolated from native app build outputs.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

PROJECT = Path(__file__).resolve().parent.parent
VENDORED_LVGL = PROJECT / "third_party/lvgl"
DEFAULT_LVGL = (VENDORED_LVGL if (VENDORED_LVGL / "lvgl.h").is_file()
                else PROJECT.parents[1] / "SDK/github_source/lvgl/lvgl_9_5/lvgl")


def run(command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(map(str, command))}\n"
                           + result.stderr.decode(errors="replace"))
    return result


def chunk(kind, data):
    return (struct.pack("!I", len(data)) + kind + data
            + struct.pack("!I", zlib.crc32(kind + data) & 0xffffffff))


def png(raw, description):
    if len(raw) != 320 * 170 * 2:
        raise ValueError(f"Expected 108800 RGB565 bytes, got {len(raw)}")
    rows = bytearray()
    for y in range(170):
        rows.append(0)
        for x in range(320):
            value = struct.unpack_from("<H", raw, (y * 320 + x) * 2)[0]
            rows.extend((((value >> 11) & 31) * 255 // 31,
                         ((value >> 5) & 63) * 255 // 63, (value & 31) * 255 // 31))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack("!2I5B", 320, 170, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"Description\0" + description.encode("ascii"))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lvgl", type=Path, default=DEFAULT_LVGL)
    parser.add_argument("--output", type=Path, default=PROJECT / "docs/screenshots")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()
    lvgl = args.lvgl.resolve()
    if not (lvgl / "lvgl.h").is_file():
        parser.error(f"LVGL source missing: {lvgl}")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    cc, cxx = shutil.which("clang"), shutil.which("clang++")
    if not cc or not cxx:
        parser.error("Host clang and clang++ are required")
    # Match the device config's widgets, fonts, theme and drawing settings.
    # Only host-incompatible platform backends and ARM assembly are disabled.
    config = '#include "' + str(PROJECT / "config/lvgl_config.h") + '"\n'
    for feature in ("LV_USE_LINUX_FBDEV", "LV_USE_EVDEV", "LV_USE_DRAW_SW_ASM"):
        config += f"#undef CONFIG_{feature}\n#define CONFIG_{feature} 0\n"
    config += "#define LV_USE_FREETYPE 0\n#define LV_USE_SDL 0\n"
    sources = sorted((lvgl / "src").rglob("*.c"))
    # Optional assembly/C++ accelerators are disabled in the preview config.
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="xqz-preview-") as temporary:
        work = Path(temporary)
        header = work / "preview_config.h"
        header.write_text(config)
        common = ["-O2", "-DLV_CONF_SKIP", "-include", str(header),
                  "-I", str(lvgl.parent), "-I", str(lvgl)]
        def compile_one(item):
            index, source = item
            obj = work / f"{index}.o"
            run([cc, "-std=gnu99", *common, "-c", str(source), "-o", str(obj)])
            return obj
        print(f"Building host LVGL from {len(sources)} C sources...", flush=True)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            objects = list(pool.map(compile_one, enumerate(sources)))
        executable = work / "preview"
        run([cxx, "-std=c++17", *common, str(PROJECT / "tools/preview.cpp"),
             *map(str, objects), "-o", str(executable)])
        run([str(executable), str(work)])
        digest = hashlib.sha256((PROJECT / "main/ui.hpp").read_bytes()).hexdigest()
        for name, selection in (("control-panel", 2), ("desktop-controls", 5)):
            description = ("Generated preview, not a real-device capture. Actual shared main/ui.hpp; "
                           f"LVGL 9.5; RGB565 320x170; selection={selection}; "
                           "sample USB connected, display on, 1280x720@60, scale 1.25, "
                           f"normal, autostart on; ui.hpp SHA256={digest}")
            destination = output / f"{name}.png"
            destination.write_bytes(png((work / f"{name}.rgb565").read_bytes(), description))
            print(f"Generated preview: {destination} ({destination.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
