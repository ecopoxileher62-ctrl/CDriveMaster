"""Build an installation medium that a UEFI firmware can boot.

The evaluation image of Windows carries the EFI programs but no boot record
that a firmware can use, so a machine that is pointed at it finds nothing to
start.  The files themselves are complete, so a small medium is written that
holds exactly the parts a firmware needs and points at the rest.

The medium holds:

    EFI\\BOOT\\BOOTX64.EFI     the loader the firmware starts
    EFI\\Microsoft\\Boot       the boot configuration and the loader it names
    sources\\boot.wim          the setup environment
    boot\\boot.sdi             the description of that environment
    autounattend.xml          the answer file, read from the root of a medium

The boot record is written in the EFI form of El Torito, so the firmware can
start the medium directly.  The image of the bootloader that the El Torito
record needs is taken from the original medium, because that is the piece
that the firmware and the loader have to agree on.

The result is written next to the original medium.
"""

from __future__ import annotations

import argparse
import struct
import sys
import traceback
from pathlib import Path

try:
    import pycdlib
except ImportError:  # pragma: no cover - the dependency is checked at runtime
    pycdlib = None


#: The parts of the original medium that the new one carries.
EFI_DIRECTORY = "efi"
SETUP_IMAGE = ("sources", "boot.wim")
SETUP_DESCRIPTION = ("boot", "boot.sdi")
BOOTLOADER_IMAGE = ("efi", "microsoft", "boot", "efisys.bin")

ANSWER_FILE_NAME = "autounattend.xml"
VOLUME_ID = "CDMPE"


def _iso_name(name: str) -> str:
    """The name of a file in the ISO 9660 tree."""
    return name.upper()


def _joliet_name(name: str) -> str:
    """The name of a file in the Joliet tree, which is the one that is read."""
    return name.lower()


def _udf_name(name: str) -> str:
    """The name of a file in the UDF tree, which keeps the names in capitals."""
    return name.upper()


class MediaBuilder:
    """Collects the files of the new medium before they are written."""

    def __init__(self) -> None:
        self.files: list[tuple[str, Path]] = []

    def add_tree(self, source: Path, prefix: str) -> int:
        """Add every file of a folder."""
        count = 0
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            target = f"{prefix}/{relative.as_posix()}"
            self.files.append((target, path))
            count += 1
        return count

    def add_file(self, source: Path, target: str) -> None:
        self.files.append((target, source))


def _write_boot_record_in_the_expected_layout(target: Path) -> bool:
    """Put the boot record and the boot catalog where a firmware looks.

    Two things are written by hand, because the library leaves them out:

    * The pointer of the boot catalog belongs in the reserved bytes of the
      boot record, and the signature that tells a firmware that the record
      is there belongs at its end.  The library keeps the pointer in the boot
      system use area instead, and it reads the pointer from there.
    * The entry of the catalog has to say that it is an EFI entry, which
      means the media type 239 and the platform id 239.  The library offers
      no media type for that, so the two bytes are written here.
    """
    sector_size = 2048
    with target.open("r+b") as handle:
        handle.seek(16 * sector_size)
        for _ in range(8):
            start = handle.tell()
            descriptor = bytearray(handle.read(sector_size))
            if len(descriptor) < sector_size or descriptor[0] == 0xFF:
                break
            if descriptor[0] != 0 or descriptor[1:6] != b"CD001":
                continue
            catalog = struct.unpack_from("<I", descriptor, 71)[0]
            if catalog == 0:
                continue
            struct.pack_into("<I", descriptor, 39, catalog)
            descriptor[71:73] = b"\x55\xaa"
            handle.seek(start)
            handle.write(descriptor)

            # The entry of the catalog sits behind the validation entry.
            handle.seek(catalog * sector_size)
            entries = bytearray(handle.read(sector_size))
            if len(entries) >= 64 and entries[32] == 0x88:
                entries[33] = 0xEF
                entries[36:38] = b"\xef\x00"
                handle.seek(catalog * sector_size)
                handle.write(entries)
            return True
    return False


def build_from_tree(root: Path, answer_file: Path, target: Path) -> dict:
    """Write a medium from a folder that holds the extracted files."""
    if pycdlib is None:
        raise RuntimeError("the pycdlib package is required to build the medium")

    builder = MediaBuilder()
    added = builder.add_tree(root / EFI_DIRECTORY, EFI_DIRECTORY)
    setup = root.joinpath(*SETUP_IMAGE)
    if not setup.is_file():
        raise RuntimeError(f"the setup environment is missing at {setup}")
    builder.add_file(setup, "/".join(SETUP_IMAGE))
    description = root.joinpath(*SETUP_DESCRIPTION)
    if description.is_file():
        builder.add_file(description, "/".join(SETUP_DESCRIPTION))
    bootloader = root.joinpath(*BOOTLOADER_IMAGE)
    if not bootloader.is_file():
        raise RuntimeError(f"the bootloader image is missing at {bootloader}")

    iso = pycdlib.PyCdlib()
    # The folders of the original medium carry names that are longer than the
    # eight characters the first interchange level allows.  The setup reads
    # the Joliet names, so the longer form is used in both trees.
    #
    # The medium also carries a UDF tree, because the loader of the original
    # medium reads the files from that tree, and it does not read the other
    # ones.
    iso.new(interchange_level=3, joliet=3, udf="2.60", vol_ident=VOLUME_ID)

    # The folders have to exist before the files that live in them.
    folders = set()
    for name, _ in builder.files:
        parts = name.split("/")[:-1]
        for index in range(len(parts)):
            folders.add("/".join(parts[: index + 1]))
    for folder in sorted(folders):
        parts = folder.split("/")
        iso.add_directory(
            iso_path="/" + "/".join(_iso_name(part) for part in parts),
            joliet_path="/" + "/".join(_joliet_name(part) for part in parts),
            udf_path="/" + "/".join(_udf_name(part) for part in parts),
        )

    # The files are handed over as streams, because the setup environment is
    # far too large to hold in memory.  The streams stay open until the image
    # is written, because that is the moment the contents are read.
    streams = []
    try:
        for name, path in builder.files:
            parts = name.split("/")
            handle = path.open("rb")
            streams.append(handle)
            iso.add_fp(
                handle,
                path.stat().st_size,
                iso_path="/" + "/".join(_iso_name(part) for part in parts) + ";1",
                joliet_path="/" + "/".join(_joliet_name(part) for part in parts),
                udf_path="/" + "/".join(_udf_name(part) for part in parts),
            )

        if answer_file.is_file():
            handle = answer_file.open("rb")
            streams.append(handle)
            iso.add_fp(
                handle,
                answer_file.stat().st_size,
                iso_path=f"/{_iso_name(ANSWER_FILE_NAME)};1",
                joliet_path=f"/{_joliet_name(ANSWER_FILE_NAME)}",
                udf_path=f"/{_udf_name(ANSWER_FILE_NAME)}",
            )

        # The boot record of the firmware points at the image of the
        # bootloader.  The image has to be on the medium first, because the
        # record names the place inside the medium rather than a place on the
        # disk of the machine.
        handle = bootloader.open("rb")
        streams.append(handle)
        iso.add_fp(
            handle,
            bootloader.stat().st_size,
            iso_path="/BOOT/EFISYS.BIN",
            joliet_path="/boot/efisys.bin",
            udf_path="/BOOT/EFISYS.BIN",
        )
        iso.add_eltorito(
            bootfile_path="/BOOT/EFISYS.BIN",
            efi=True,
            media_name="noemul",
        )

        if target.exists():
            try:
                target.unlink()
            except OSError:
                # The image is written over the old one anyway.
                pass
        iso.write(str(target))
        fixed = _write_boot_record_in_the_expected_layout(target)
    finally:
        for handle in streams:
            handle.close()
        iso.close()

    return {
        "files": added + len(builder.files),
        "bytes": target.stat().st_size,
        "boot_record": "corrected" if fixed else "left as the library wrote it",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True,
                        help="the folder that holds the extracted files")
    parser.add_argument("--answer", default="",
                        help="the answer file that the setup reads")
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    if not root.is_dir():
        print("the folder with the extracted files does not exist", file=sys.stderr)
        return 2
    answer = Path(args.answer) if args.answer else Path("")
    try:
        report = build_from_tree(root, answer, Path(args.target))
    except Exception as exc:
        print(f"could not build the medium: {exc}", file=sys.stderr)
        traceback.print_exc()
        return 1
    print(f"wrote {args.target} ({report['bytes']} bytes, {report['files']} files, "
          f"boot record {report['boot_record']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
