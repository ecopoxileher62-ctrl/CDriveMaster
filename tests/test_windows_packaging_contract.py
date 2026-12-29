import unittest
from pathlib import Path


class WindowsPackagingContractTests(unittest.TestCase):
    def test_gui_and_cleaner_frozen_entrypoints_exist(self):
        root=Path(__file__).parents[1]
        gui=(root/"src/cdrivemaster/gui_entry.py").read_text(encoding="utf-8")
        cleaner=(root/"src/cdrivemaster/cleaner_entry.py").read_text(encoding="utf-8")
        self.assertIn("from cdrivemaster.gui import launch",gui)
        self.assertIn("from cdrivemaster.cleaner_center import launch_standalone",cleaner)

    def test_windows_build_is_explicitly_windows_only(self):
        root=Path(__file__).parents[1]
        script=(root/"packaging/windows/build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("Windows packaging must run on Windows 10/11",script)
        self.assertIn("Python 3.11+ x64 is required",script)
        self.assertIn("unittest discover",script)
        self.assertIn("PyInstaller",script)

    def test_release_gate_blocks_claim_of_production_readiness_without_real_windows(self):
        root=Path(__file__).parents[1]
        gate=(root/"docs/WINDOWS_RELEASE_GATE_G7.2.md").read_text(encoding="utf-8")
        self.assertIn("does **not** contain a built",gate)
        self.assertIn("real Windows hardware",gate)
        self.assertIn("Uninstall",gate)

    def test_installer_does_not_force_admin_at_startup(self):
        root=Path(__file__).parents[1]
        iss=(root/"packaging/windows/CDriveMaster.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest",iss)
        self.assertIn("PrivilegesRequiredOverridesAllowed=dialog",iss)


if __name__=="__main__":
    unittest.main()
