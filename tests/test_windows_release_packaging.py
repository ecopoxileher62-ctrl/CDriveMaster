import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WindowsReleasePackagingTests(unittest.TestCase):
    def test_project_and_inno_fallback_versions_match(self):
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        installer = (ROOT / "packaging/windows/CDriveMaster.iss").read_text(encoding="utf-8")
        version = re.search(r'^version = "([^"]+)"$', project, re.M).group(1)
        fallback = re.search(r'#define AppVersion "([^"]+)"', installer).group(1)
        self.assertEqual(version, fallback)

    def test_build_script_requires_windows_x64_and_tkinter(self):
        script = (ROOT / "packaging/windows/build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("Windows 10/11", script)
        self.assertIn("Is64BitOperatingSystem", script)
        self.assertIn("import sys,struct,tkinter", script)
        self.assertIn("--self-check", script)

    def test_installer_is_not_silently_skipped(self):
        script = (ROOT / "packaging/windows/build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("explicitly pass -SkipInstaller", script)
        self.assertIn("Inno Setup compiler", script)
        self.assertIn("Get-FileHash -Algorithm SHA256", script)

    def test_installed_shortcuts_use_application_directory(self):
        installer = (ROOT / "packaging/windows/CDriveMaster.iss").read_text(encoding="utf-8")
        self.assertNotIn('WorkingDir: "{userdocs}"', installer)
        self.assertGreaterEqual(installer.count('WorkingDir: "{app}"'), 3)

    def test_user_data_is_not_deleted_by_uninstaller_rules(self):
        installer = (ROOT / "packaging/windows/CDriveMaster.iss").read_text(encoding="utf-8")
        self.assertNotIn("[UninstallDelete]", installer)
        self.assertIn("DefaultDirName={autopf}\\C Drive Master", installer)

    def test_executables_declare_per_monitor_dpi_awareness(self):
        manifest = (ROOT / "packaging/windows/cdm_windows.manifest").read_text(encoding="utf-8")
        self.assertIn("PerMonitorV2", manifest)
        self.assertIn("dpiAware", manifest)
        self.assertIn("longPathAware", manifest)
        self.assertIn("asInvoker", manifest)
        for spec_name in ("CDriveMaster.spec", "CDriveMaster-CleanupCenter.spec"):
            spec = (ROOT / "packaging/windows" / spec_name).read_text(encoding="utf-8")
            self.assertIn("cdm_windows.manifest", spec)

    def test_manual_acceptance_checklist_exists(self):
        checklist = ROOT / "docs/G8.0.5_WINDOWS_ACCEPTANCE.md"
        self.assertTrue(checklist.is_file())
        content = checklist.read_text(encoding="utf-8")
        for phrase in ("休眠关闭", "虚拟内存迁移", "系统还原", "卸载", "DPI"):
            self.assertIn(phrase, content)


if __name__ == "__main__":
    unittest.main()
