"""Generate PNG app icons (192, 512, maskable 512) matching frontend/icons/icon.svg.

Pure standard library (no image dependencies). Re-run after changing the mark:
    .venv\\Scripts\\python scripts\\make_icons.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "frontend" / "icons"

BG = (0x0B, 0x0F, 0x19)
C1 = (0x38, 0xBD, 0xF8)
C2 = (0x63, 0x66, 0xF1)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def _dist_to_u(x: float, y: float) -> float:
    """Distance (in 64-unit space) to the U stroke centreline: two verticals + half circle."""
    cx, cy, r = 32.0, 34.0, 13.0
    if y <= cy:
        d_left = math.hypot(x - 19, max(16 - y, 0, y - cy))
        d_right = math.hypot(x - 45, max(16 - y, 0, y - cy))
        return min(d_left, d_right)
    return abs(math.hypot(x - cx, y - cy) - r)


def render(size: int, *, maskable: bool) -> bytes:
    # Maskable icons keep the mark inside the central 80% safe zone and fill the full square.
    scale = 0.72 if maskable else 1.0
    rows = []
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            u = (px + 0.5) / size * 64
            v = (py + 0.5) / size * 64
            x = 32 + (u - 32) / scale
            y = 32 + (v - 32) / scale
            alpha = 255
            if not maskable:
                # Rounded-rect corners (rx=14).
                qx = max(abs(u - 32) - (32 - 14), 0)
                qy = max(abs(v - 32) - (32 - 14), 0)
                edge = math.hypot(qx, qy) - 14
                alpha = int(255 * min(max(0.5 - edge * size / 64, 0), 1))
            color = BG
            stroke = 3.5 - _dist_to_u(x, y)
            cover = min(max(stroke * size / 64 / scale + 0.5, 0), 1)
            if cover > 0:
                color = _mix(BG, _mix(C1, C2, min(max((x + y) / 128, 0), 1)), cover)
            dot = 4 - math.hypot(x - 32, y - 34)
            dcover = min(max(dot * size / 64 / scale + 0.5, 0), 1)
            if dcover > 0:
                color = _mix(color, C1, dcover)
            row += bytes((*color, alpha))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "icon-192.png").write_bytes(render(192, maskable=False))
    (OUT / "icon-512.png").write_bytes(render(512, maskable=False))
    (OUT / "icon-maskable-512.png").write_bytes(render(512, maskable=True))


if __name__ == "__main__":
    main()
