"""Contract tests for the Windows 10 guest media and the guest harness.

The guest run is expensive, and a mistake in the harness only shows up after
a full installation.  These tests therefore pin down the details that make an
unattended installation possible at all, so that a mistake is caught by the
test suite rather than by an hour of waiting.
"""

import importlib.util
import io
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "tools/acceptance/windows10_vm_harness.ps1"
BUILDER = ROOT / "tools/acceptance/build_answer_media.py"
INSPECTOR = ROOT / "tools/acceptance/inspect_iso_boot.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _decode_name(raw) -> str:
    """The Joliet tree keeps its names in the wide character encoding."""
    if isinstance(raw, str):
        return raw
    try:
        return raw.decode("utf-16-be")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


class AnswerMediaNameTests(unittest.TestCase):
    """The setup only reads a file called autounattend.xml from a medium."""

    def test_the_builder_writes_the_name_the_setup_looks_for(self):
        source = BUILDER.read_text(encoding="utf-8")
        self.assertIn("autounattend.xml", source)

    def test_the_image_carries_the_automatic_name_in_the_joliet_tree(self):
        builder = _load_module("answer_media_builder", BUILDER)
        try:
            import pycdlib
        except ImportError:
            self.skipTest("pycdlib is not available")
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "autounattend.xml"
            source.write_bytes(b"<unattend/>")
            target = Path(folder) / "answer.iso"
            builder.build_iso(source, target)
            iso = pycdlib.PyCdlib()
            iso.open(str(target))
            try:
                facade = iso.get_joliet_facade()
                names = [_decode_name(record.file_identifier())
                         for record in facade.list_children("/")]
                self.assertIn("autounattend.xml", names)
                with tempfile.TemporaryFile() as handle:
                    facade.get_file_from_iso_fp(handle, "/autounattend.xml")
                    handle.seek(0)
                    self.assertEqual(handle.read(), b"<unattend/>")
            finally:
                iso.close()


class HarnessAnswerFileTests(unittest.TestCase):
    def setUp(self):
        self.script = HARNESS.read_text(encoding="utf-8-sig")

    def _unattend(self) -> str:
        match = re.search(r'\$unattend = @"(.*?)"@', self.script, re.S)
        self.assertIsNotNone(match)
        return match.group(1).lstrip("\r\n")

    def test_the_answer_file_is_on_the_medium_before_the_machine_starts(self):
        """The setup reads the answer file while it is still in its own
        environment, so it has to be in place before the start."""
        written = self.script.index("build_uefi_media.py")
        start = self.script.index("Start-VM -Name $VmName -ErrorAction Stop")
        self.assertLess(written, start, "the answer file is written too late")

    def test_the_answer_file_media_is_built_before_the_machine_starts(self):
        """Without such a medium the answer file travels on a medium of its
        own, and that medium has to be attached before the start."""
        build = self.script.index("build_answer_media.py")
        start = self.script.index("Start-VM -Name $VmName -ErrorAction Stop")
        self.assertLess(build, start, "the answer file media is built too late")

    def test_the_installation_targets_the_first_partition_of_the_second_disk(self):
        """The disk that carries the boot programs is the first one the setup
        environment sees, so the target of the installation is the second
        one, and it holds exactly one partition."""
        unattend = self._unattend()
        self.assertIn("<DiskID>1</DiskID>", unattend)
        self.assertIn("<PartitionID>1</PartitionID>", unattend)

    def test_the_boot_medium_and_the_target_disk_are_separate(self):
        """Two devices remove every guess about which partition the
        installation belongs on."""
        self.assertIn("BootIsoPath", self.script)
        self.assertIn("InstallVhdPath", self.script)

    def test_the_partition_grows_instead_of_asking_for_a_fixed_size(self):
        """A size in megabytes would create a tiny partition, and wiping the
        disk would take the boot partition with it."""
        unattend = self._unattend()
        self.assertNotIn("<Size>", unattend)
        self.assertNotIn("WillWipeDisk", unattend)

    def test_the_boot_disk_and_the_target_disk_are_separate(self):
        """Two devices remove every guess about which partition the
        installation belongs on."""
        self.assertIn("BootIsoPath", self.script)
        self.assertIn("InstallVhdPath", self.script)

    def test_the_answer_file_names_the_product_key(self):
        """The setup stops with a complaint that it cannot read the key from
        the answer file when the element is missing, even though the image
        carries a key of its own."""
        unattend = self._unattend()
        self.assertIn("<ProductKey>", unattend)
        self.assertIn("VK7JG-NPHTM-C97JM-9MPGT-3V66T", unattend)

    def test_the_answer_file_names_the_image_and_the_target(self):
        """Without the name of the image the setup asks which one to install,
        and without the target it asks where to install it."""
        unattend = self._unattend()
        self.assertIn("/IMAGE/INDEX", unattend)
        self.assertIn("<PartitionID>1</PartitionID>", unattend)

    def test_the_answer_file_uses_the_automatic_name(self):
        self.assertIn("autounattend.xml", self.script)

    def test_the_harness_takes_a_lock_so_two_runs_cannot_fight(self):
        self.assertIn("harness.lock", self.script)

    def test_both_generations_are_supported(self):
        self.assertIn("ValidateSet(1, 2)", self.script)
        self.assertIn("-Generation $Generation", self.script)

    def test_the_installation_is_detected_through_the_command_channel(self):
        """The integration services only run once the guest is installed, so
        waiting for them is what tells the installation apart from a media
        that never boots."""
        self.assertIn("Invoke-GuestCommand", self.script)
        self.assertIn("Invoke-Command -VMName $name -ScriptBlock { $env:COMPUTERNAME }",
                      self.script)

    def test_the_wait_on_the_command_channel_is_bound(self):
        """The channel does not report an error while the guest is not there
        yet, it simply waits, so the wait has to be bound."""
        self.assertIn("Wait-Job $job -Timeout", self.script)


class IsoInspectionTests(unittest.TestCase):
    """The boot structure reader is used to decide which media can boot."""

    def setUp(self):
        self.module = _load_module("iso_boot_inspector", INSPECTOR)

    def _boot_record(self, catalog_sector: int) -> bytes:
        payload = bytearray(2048)
        payload[0] = 0  # the boot record volume descriptor
        payload[1:6] = b"CD001"
        payload[7:39] = b"EL TORITO SPECIFICATION".ljust(32, b"\x00")
        struct.pack_into("<I", payload, 39, catalog_sector)
        payload[71:73] = b"\x55\xaa"
        return bytes(payload)

    def test_the_boot_record_is_told_apart_from_the_primary_descriptor(self):
        self.assertTrue(self.module.is_boot_record(self._boot_record(100)))
        primary = bytearray(2048)
        primary[0] = 1
        primary[1:6] = b"CD001"
        self.assertFalse(self.module.is_boot_record(bytes(primary)))

    def test_the_catalog_entries_are_read_with_the_right_field_offsets(self):
        catalog = bytearray(128)
        catalog[0] = 0x01
        catalog[1] = 0x00
        # The initialisation entry starts after the validation entry.
        catalog[32] = 0x88  # bootable
        catalog[33] = 0x02  # a cd rom image
        struct.pack_into("<H", catalog, 32 + 6, 400)
        struct.pack_into("<I", catalog, 32 + 8, 9000)
        entries = self.module.parse_eltorito_catalog(bytes(catalog))
        entries = [entry for entry in entries if entry.get("kind") == "entry"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["media_type"], 2)
        self.assertEqual(entries[0]["sector_count"], 400)
        self.assertEqual(entries[0]["load_rba"], 9000)
        self.assertFalse(entries[0]["uefi"])

    def test_an_efi_entry_is_recognised(self):
        catalog = bytearray(128)
        catalog[0] = 0x01
        catalog[32] = 0x88
        catalog[33] = 0xEF  # an EFI boot image
        struct.pack_into("<I", catalog, 32 + 8, 1234)
        entries = self.module.parse_eltorito_catalog(bytes(catalog))
        entries = [entry for entry in entries if entry.get("kind") == "entry"]
        self.assertTrue(entries[0]["uefi"])


class BootableMediumTests(unittest.TestCase):
    """The medium that the firmware boots is written by this tool."""

    def setUp(self):
        self.source = (ROOT / "tools/acceptance/build_uefi_media.py").read_text(encoding="utf-8")

    def test_the_medium_carries_a_boot_record_that_the_firmware_understands(self):
        self.assertIn("add_eltorito", self.source)
        self.assertIn("efi=True", self.source)

    def test_the_loader_of_the_original_medium_is_reused(self):
        """The firmware and the loader have to agree, so the loader of the
        original medium is used instead of a new one."""
        self.assertIn("efisys.bin", self.source)

    def test_the_setup_environment_travels_with_the_medium(self):
        self.assertIn("boot.wim", self.source)
        self.assertIn("boot.sdi", self.source)

    def test_the_answer_file_is_read_from_the_root_of_the_medium(self):
        self.assertIn("autounattend.xml", self.source)

    def test_the_names_of_the_original_medium_survive(self):
        """The setup reads the Joliet names, and those have to stay the same
        as on the original medium."""
        self.assertIn("joliet_path", self.source)


class GuestInterpreterTests(unittest.TestCase):
    """The guest needs an interpreter that carries tkinter."""

    def test_the_packer_ships_with_the_harness(self):
        packer = ROOT / "tools/acceptance/package_guest_python.ps1"
        self.assertTrue(packer.is_file())

    def test_the_packer_keeps_tkinter_and_the_standard_library(self):
        packer = (ROOT / "tools/acceptance/package_guest_python.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Lib", packer)
        self.assertIn("tcl", packer)
        self.assertIn("DLLs", packer)


if __name__ == "__main__":
    unittest.main()
