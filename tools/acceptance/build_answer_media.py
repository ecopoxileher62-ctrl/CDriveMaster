"""Build the ISO image that carries the unattended installation answer file.

The Windows setup reads an answer file from a media device.  The Windows SDK
tool that normally writes such an image is not installed on the build
machine, so the image is produced here with pycdlib.

Two details decide whether the setup finds the file at all:

* The name.  The setup only picks up a file called ``autounattend.xml`` in the
  root of a removable medium; a file called ``unattend.xml`` is ignored
  there and is only read from a few other places.  The image therefore
  carries the automatic name.
* The Joliet path.  Without it the file is present in the ISO 9660 tree but
  invisible when the image is mounted, because Windows reads the Joliet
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


#: The name the setup looks for in the root of the media.
DEFAULT_JOLIET_NAME = "autounattend.xml"

#: The matching ISO 9660 name.  It is longer than the 8.3 form, so the image
#: is written with interchange level 3, which allows long names.
DEFAULT_ISO_NAME = "AUTOUNATTEND.XML"


def build_iso(
    source: Path,
    target: Path,
    joliet_name: str = DEFAULT_JOLIET_NAME,
    iso_name: str = DEFAULT_ISO_NAME,
    volume_id: str = "CDMANSWER",
) -> None:
    """Write the answer file into a bootable image."""
    if pycdlib is None:
        raise RuntimeError("the pycdlib package is required to build the answer file media")
    payload = source.read_bytes()
    iso = pycdlib.PyCdlib()
    # Interchange level 3 is needed because the automatic answer file name is
    # longer than the 8.3 form that level 1 allows.
    iso.new(interchange_level=3, joliet=3, vol_ident=volume_id)
    iso.add_fp(io.BytesIO(payload), len(payload),
               iso_path=f"/{iso_name};1", joliet_path=f"/{joliet_name.lower()}")
    iso.write(str(target))
    iso.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--name", default=DEFAULT_JOLIET_NAME,
                        help="the name the setup looks for in the root of the media")
    args = parser.parse_args()
    source = Path(args.source)
    target = Path(args.target)
    if not source.is_file():
        print("the source file does not exist", file=sys.stderr)
        return 2
    try:
        build_iso(source, target, joliet_name=args.name)
    except Exception as exc:
        print(f"could not build the answer file media: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
