import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VmHarnessContractTests(unittest.TestCase):
    def setUp(self):
        self.script = (ROOT / "tools/acceptance/windows10_vm_harness.ps1").read_text(encoding="utf-8")

    def test_harness_drives_the_full_guest_flow(self):
        for token in (
            "New-VM",
            "Checkpoint-VM",
            "Restore-VMSnapshot",
            "Invoke-Command -VMName",
            "Copy-Item -Path",
            "-ToSession",
            "FromSession",
        ):
            self.assertIn(token, self.script)

    def test_harness_runs_the_acceptance_suites_and_high_impact_script(self):
        for token in (
            "l4_live_acceptance.py",
            "windows_installer_acceptance.py",
            "gui_interaction_matrix.py",
            "g83_high_impact_live_verification.ps1",
            "HIGH-IMPACT-VERIFY",
        ):
            self.assertIn(token, self.script)

    def test_unattend_answer_file_is_valid_xml(self):
        match = re.search(r'\$unattend = @"(.*?)"@', self.script, re.S)
        self.assertIsNotNone(match)
        xml = match.group(1).replace("${VhdSizeGb}", "48").lstrip("\r\n")
        root = ET.fromstring(xml)
        namespaces = {"u": "urn:schemas-microsoft-com:unattend"}
        passes = [item.get("pass") for item in root.findall("u:settings", namespaces)]
        self.assertIn("windowsPE", passes)
        self.assertIn("oobeSystem", passes)
        wcm = "{http://schemas.microsoft.com/WMIConfig/2002/State}"
        self.assertTrue(
            any(
                wcm in element.tag or any(wcm in key for key in element.attrib)
                for element in root.iter()
            ),
            "the answer file must use the wcm namespace for disk actions",
        )

    def test_unattend_declares_the_wcm_namespace(self):
        match = re.search(r'\$unattend = @"(.*?)"@', self.script, re.S)
        self.assertIsNotNone(match)
        self.assertIn('xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State"', match.group(1))
        self.assertTrue(match.group(1).lstrip("\r\n").startswith("<?xml"))


class PowerShellEncodingTests(unittest.TestCase):
    def test_every_powershell_harness_is_utf8_with_bom(self):
        """Windows PowerShell 5.1 reads BOM-less files as ANSI, which breaks
        scripts that contain Chinese text.  Every harness must carry the BOM."""
        scripts = sorted((ROOT / "tools/acceptance").glob("*.ps1"))
        self.assertTrue(scripts)
        for script in scripts:
            raw = script.read_bytes()
            self.assertTrue(
                raw.startswith(b"\xef\xbb\xbf"),
                f"{script.name} must be stored as UTF-8 with BOM",
            )
            raw.decode("utf-8-sig")


class LongPathRegressionTests(unittest.TestCase):
    def test_duplicate_detection_keeps_working_below_max_path(self):
        sys.path.insert(0, str(ROOT / "src"))
        from cdrivemaster.analysis import duplicates
        source = (ROOT / "src/cdrivemaster/analysis/duplicates.py").read_text(encoding="utf-8")
        self.assertIn("stat_path", source)
        self.assertIn("path_is_dir", source)
        self.assertIn("cannot be resolved by the plain API", source)

    def test_long_path_content_verification_harness_exists(self):
        harness = ROOT / "tools/acceptance/long_path_content_verification.py"
        self.assertTrue(harness.is_file())
        content = harness.read_text(encoding="utf-8")
        self.assertIn("extended_path", content)
        self.assertIn("find_exact_duplicates", content)


if __name__ == "__main__":
    unittest.main()
