"""Inspect the El Torito and UDF boot structures of an ISO image.

The question this answers is narrow and practical: can a UEFI firmware boot
this image?  Two different mechanisms can carry that answer, and both have to
be checked, because a firmware will only look at the one it understands.

The first is the El Torito boot record in the ISO 9660 volume descriptor
set.  A "no emulation" entry for a hard disk image is the BIOS path; an
"EFI boot image" entry is the UEFI path.  The boot catalog is a sequence of
validation entries followed by one or more initialisation entries, so the
entries are walked to see whether an EFI one exists.

The second is the El Torito boot record inside UDF, which is what modern
Microsoft media uses.  Its presence is checked through the anchor volume
descriptor pointer, which always lives in the last sector of the image.

The output is a short text report.  Nothing is modified.
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

SECTOR = 2048
# The boot record volume descriptor is the descriptor with the type 0; the
# primary volume descriptor carries the type 1.
BRVD_TYPE = 0
PVD_TYPE = 1
ELTORITO_BOOT_INDICATOR = b"\x55\xaa"
ELTORITO_BOOT_IDENTIFIER = b"EL TORITO SPECIFICATION"

# The UDF descriptor tags that matter here.
UDF_ANCHOR_TAG = 2
UDF_BOOT_RECORD_TAG = 9

# The El Torito media types that the boot catalog uses.
MEDIA_NO_EMULATION = 0
MEDIA_HARD_DISK = 1
MEDIA_CDROM = 2


def read_sector(image: "ImageFile", sector: int) -> bytes:
    image.seek(sector * SECTOR)
    return image.read(SECTOR)


def find_volume_descriptors(image: "ImageFile") -> list[tuple[int, int, bytes]]:
    """Return the (sector, type, payload) of every volume descriptor."""
    descriptors: list[tuple[int, int, bytes]] = []
    sector = 16
    while True:
        payload = read_sector(image, sector)
        if len(payload) < SECTOR:
            break
        kind = payload[0]
        if kind == 0xFF:
            break
        descriptors.append((sector, kind, payload))
        sector += 1
    return descriptors


def is_boot_record(payload: bytes) -> bool:
    """Tell a boot record volume descriptor from a primary one.

    Both use the descriptor type 1, so they are separated by the boot system
    identifier that only the boot record carries.
    """
    return payload[1:6] == b"CD001" and payload[7:39].startswith(ELTORITO_BOOT_IDENTIFIER)


def parse_eltorito_catalog(catalog: bytes) -> list[dict]:
    """Walk the El Torito boot catalog and describe every entry."""
    entries: list[dict] = []
    if len(catalog) < 2 or catalog[0] != 0x01 or catalog[1] != 0:
        return entries
    # The validation entry fills the first thirty two bytes of the catalog,
    # so the initialisation entries start after it.
    offset = 32
    while offset + 32 <= len(catalog):
        header = catalog[offset]
        if header & 0x01:  # a section header, not an entry
            section_type = catalog[offset + 1]
            length = struct.unpack_from("<H", catalog, offset + 2)[0]
            if section_type == 0x03:  # the section header points at the catalog
                catalog_offset = struct.unpack_from("<I", catalog, offset + 8)[0]
                entries.append({
                    "kind": "catalog_pointer",
                    "catalog_sector": catalog_offset,
                })
            offset += length
            continue
        if header == 0x00:
            break
        media = catalog[offset + 1]
        # The initialisation entry keeps the sector count and the load address
        # in its first twelve bytes.
        sector_count = struct.unpack_from("<H", catalog, offset + 6)[0]
        load_rba = struct.unpack_from("<I", catalog, offset + 8)[0]
        system_type = struct.unpack_from("<H", catalog, offset + 4)[0]
        entries.append({
            "kind": "entry",
            "boot_indicator": header,
            "media_type": media,
            "system_type": system_type,
            "sector_count": sector_count,
            "load_rba": load_rba,
            "uefi": media == 0xEF or system_type == 0xEF,
        })
        offset += 32
    return entries


def inspect_eltorito(image: "ImageFile") -> list[dict]:
    """Return the boot catalog entries of the ISO 9660 El Torito record."""
    results: list[dict] = []
    for sector, kind, payload in find_volume_descriptors(image):
        if kind != BRVD_TYPE or not is_boot_record(payload):
            continue
        if payload[71:73] != ELTORITO_BOOT_INDICATOR:
            continue
        catalog_sector = struct.unpack_from("<I", payload, 39)[0]
        catalog = read_sector(image, catalog_sector)
        for entry in parse_eltorito_catalog(catalog):
            entry["source"] = "iso9660"
            results.append(entry)
    return results


def inspect_udf(image: "ImageFile", file_size: int) -> dict:
    """Look for the UDF anchor and the UDF El Torito boot record.

    Modern Microsoft media carries the UEFI boot path in UDF rather than in
    the ISO 9660 boot record, so the anchor and the UDF boot record are
    looked for directly.
    """
    report: dict = {
        "anchor_found": False,
        "udf_eltorito": False,
        "efi_loader_present": False,
    }
    last_sector = file_size // SECTOR - 1
    for attempt in range(8):
        sector = last_sector - attempt
        if sector < 0:
            break
        payload = read_sector(image, sector)
        if len(payload) < SECTOR:
            continue
        tag = struct.unpack_from("<H", payload, 0)[0]
        if tag == UDF_ANCHOR_TAG:
            report["anchor_found"] = True
            # The anchor carries the extent of the main volume descriptor
            # sequence: the length first and the block address second.
            extent_location = struct.unpack_from("<I", payload, 20)[0]
            break

    if report["anchor_found"] and extent_location:
        sector = extent_location
        for _ in range(32):
            payload = read_sector(image, sector)
            if len(payload) < SECTOR:
                break
            tag = struct.unpack_from("<H", payload, 0)[0]
            length = struct.unpack_from("<I", payload, 24)[0]
            if tag == UDF_BOOT_RECORD_TAG:
                report["udf_eltorito"] = True
                break
            if tag == 8 or length == 0:
                break
            sector += max(1, (length + SECTOR - 1) // SECTOR)

    # The EFI loader file tells whether the media even carries a UEFI
    # program, regardless of which boot record points at it.
    report["efi_loader_present"] = _has_efi_loader(image)
    return report


def _has_efi_loader(iso_path: Path) -> bool:
    """Check for the standard EFI loader path inside the image tree."""
    try:
        import pycdlib
    except ImportError:
        return False
    iso = pycdlib.PyCdlib()
    try:
        iso.open(str(iso_path))
    except Exception:
        return False
    try:
        for facade_name, transform in (("get_iso9660_facade", str.upper),
                                       ("get_joliet_facade", str.lower)):
            facade = getattr(iso, facade_name)()
            for candidate in ("/EFI/BOOT/BOOTX64.EFI", "/EFI/BOOT/BOOTIA32.EFI"):
                parts = [p for p in candidate.split("/") if p]
                node = facade
                for part in parts:
                    try:
                        node = node[transform(part)]
                    except (KeyError, AttributeError, TypeError):
                        node = None
                        break
                if node is not None:
                    return True
    finally:
        try:
            iso.close()
        except Exception:
            pass
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iso", required=True)
    args = parser.parse_args()
    iso_path = Path(args.iso)
    if not iso_path.is_file():
        print("the image does not exist", file=sys.stderr)
        return 2

    class ImageFile:
        def __init__(self, path: Path) -> None:
            self.handle = path.open("rb")
            self.size = path.stat().st_size

        def seek(self, position: int) -> None:
            self.handle.seek(position)

        def read(self, count: int) -> bytes:
            return self.handle.read(count)

        def close(self) -> None:
            self.handle.close()

    image = ImageFile(iso_path)
    try:
        entries = inspect_eltorito(image)
        udf = inspect_udf(image, iso_path.stat().st_size)
    finally:
        image.close()

    print(f"image: {iso_path.name} ({iso_path.stat().st_size} bytes)")
    print("ISO 9660 El Torito entries:")
    if not entries:
        print("  none found")
    for entry in entries:
        if entry.get("kind") == "catalog_pointer":
            print(f"  catalog at sector {entry['catalog_sector']}")
            continue
        media_name = {
            MEDIA_NO_EMULATION: "no emulation",
            MEDIA_HARD_DISK: "hard disk image",
            MEDIA_CDROM: "cd rom image",
        }.get(entry["media_type"], f"media type {entry['media_type']}")
        marker = "UEFI" if entry["uefi"] else "BIOS"
        print(f"  {marker}: {media_name}, {entry['sector_count']} sectors, "
              f"load rba {entry['load_rba']}")
    print("UDF:")
    print(f"  anchor found: {udf['anchor_found']}")
    print(f"  UDF El Torito boot record: {udf['udf_eltorito']}")
    print(f"  EFI loader file present: {udf['efi_loader_present']}")

    has_uefi = (any(entry.get("uefi") for entry in entries)
                or udf["udf_eltorito"])
    if has_uefi:
        verdict = "a UEFI firmware can boot this image"
    elif udf["efi_loader_present"]:
        verdict = ("the media carries an EFI loader but no boot record points "
                   "at it, so a UEFI firmware cannot boot this image")
    else:
        verdict = "no UEFI boot path was found"
    print("verdict: " + verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
