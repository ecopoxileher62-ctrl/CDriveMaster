"""Build the ISO image that carries the unattended installation answer file.

The Windows setup reads an answer file from a media device.  The Windows SDK
tool that normally writes such an image is not installed on the build
machine, so the image is produced here with pycdlib.

The Joliet path matters: without it the file is present in the ISO 9660 tree
but invisible when the image is mounted, because Windows reads the Joliet
names first.
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

try:
    import pycdlib
except ImportError:  # pragma: no cover - the dependency is checked at runtime
    pycdlib = None


def build_iso(source: Path, target: Path) -> None:
    if pycdlib is None:
        raise RuntimeError("the pycdlib package is required to build the answer file media")
    payload = source.read_bytes()
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=1, joliet=3, vol_ident="CDMANSWER")
    iso.add_fp(io.BytesIO(payload), len(payload),
               iso_path="/UNATTEND.XML;1", joliet_path="/unattend.xml")
    iso.write(str(target))
    iso.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    source = Path(args.source)
    target = Path(args.target)
    if not source.is_file():
        print("the source file does not exist", file=sys.stderr)
        return 2
    try:
        build_iso(source, target)
    except Exception as exc:
        print(f"could not build the answer file media: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
