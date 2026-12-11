#!/usr/bin/env python3
"""Generate the original 256x256 monitor icon using only the standard library."""
from pathlib import Path
import struct
import zlib

SIZE = 256
SAMPLES = 3


def color(x, y):
    # A solid square canvas, with no pre-rounded outer corners or border.
    rgb = (10, 25, 35)
    # Stand and cable.
    if 118 <= x <= 138 and 180 <= y <= 211 or 88 <= x <= 168 and 211 <= y <= 219:
        rgb = (80, 229, 185)
    if 192 <= x <= 204 and 176 <= y <= 215 or 204 <= x <= 226 and 207 <= y <= 219:
        rgb = (107, 134, 243)
    # Monitor outline and inner panel.
    if 27 <= x <= 229 and 42 <= y <= 183:
        rgb = (80, 229, 185)
    if 35 <= x <= 221 and 50 <= y <= 165:
        t = (y - 50) / 115
        rgb = (int(17 + t * 5), int(59 + t * 14), int(76 + t * 13))
        # A gentle, abstract diagonal signal on the panel.
        if 61 <= x <= 100 and abs(y - (151 - x)) < 4:
            rgb = (116, 246, 210)
        if 98 <= x <= 139 and abs(y - (x - 47)) < 4:
            rgb = (116, 246, 210)
        if 137 <= x <= 192 and abs(y - (230 - x)) < 4:
            rgb = (116, 246, 210)
    if (x - 207) ** 2 + (y - 174) ** 2 <= 3 ** 2:
        rgb = (236, 255, 248)
    return rgb


def chunk(kind, data):
    return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)


def main():
    rows = []
    for y in range(SIZE):
        row = bytearray(b'\0')
        for x in range(SIZE):
            pixels = [color(x + (sx + .5) / SAMPLES, y + (sy + .5) / SAMPLES)
                      for sy in range(SAMPLES) for sx in range(SAMPLES)]
            row.extend(round(sum(p[c] for p in pixels) / len(pixels)) for c in range(3))
        rows.append(row)
    path = Path(__file__).resolve().parents[1] / 'share/images/xqz-display.png'
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', SIZE, SIZE, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(b''.join(rows), 9)) + chunk(b'IEND', b''))
    print(path)


if __name__ == '__main__':
    main()
