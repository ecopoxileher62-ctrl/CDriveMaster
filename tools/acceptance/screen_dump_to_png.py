"""Reads a screen dump of a running machine and turns it into a picture.

The monitor of the program that runs the machine can write the screen of the
machine to a file.  The file holds the picture in a plain format that holds
the pixels in the order they are on the screen, and this script turns that
into a picture that can be looked at.

The program takes the name of the file and the name of the picture to write.
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path


def read_ppm(path: Path) -> tuple[int, int, bytes]:
    """Read a picture in the plain format."""
    data = path.read_bytes()
    if not data.startswith(b"P6"):
        raise ValueError("the file does not hold a picture in the plain format")
    fields: list[int] = []
    index = 2
    while len(fields) < 3:
        while index < len(data) and data[index : index + 1].isspace():
            index += 1
        if data[index : index + 1] == b"#":
            while index < len(data) and data[index : index + 1] != b"\n":
                index += 1
            continue
        start = index
        while index < len(data) and not data[index : index + 1].isspace():
            index += 1
        fields.append(int(data[start:index]))
    index += 1
    width, height, _depth = fields
    return width, height, data[index : index + width * height * 3]


def write_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    """Write the picture as a png file."""
    raw = bytearray()
    stride = width * 3
    for row in range(height):
        raw.append(0)
        raw.extend(pixels[row * stride : (row + 1) * stride])

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    body = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))
    path.write_bytes(body)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    source = Path(args.source)
    target = Path(args.target)
    if not source.is_file():
        print("the screen dump is missing", file=sys.stderr)
        return 2
    try:
        width, height, pixels = read_ppm(source)
    except Exception as exc:
        print(f"the screen dump could not be read: {exc}", file=sys.stderr)
        return 1
    write_png(target, width, height, pixels)
    print(f"wrote {target} ({width}x{height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
