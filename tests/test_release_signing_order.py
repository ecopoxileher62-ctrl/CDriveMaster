"""Static ordering contract; actual Authenticode requires Windows."""
import unittest
from pathlib import Path


SCRIPT = (Path(__file__).resolve().parents[1] / "packaging/windows/build_windows.ps1").read_text(encoding="utf-8")


class ReleaseSigningOrderTests(unittest.TestCase):
    def test_payloads_are_signed_before_copy_and_installer_build(self):
        for target in ("$MainExe", "$CleanupExe"):
            call = f"Invoke-ReleaseSignature -Target {target}"
            self.assertIn(call, SCRIPT)
            self.assertLess(SCRIPT.index(call), SCRIPT.index("$Release = Join-Path"))
            self.assertLess(SCRIPT.index(call), SCRIPT.index('& $ISCC.Source'))

    def test_installer_is_signed_before_final_digest(self):
        call = "Invoke-ReleaseSignature -Target $Installer"
        self.assertIn(call, SCRIPT)
        self.assertLess(SCRIPT.index('& $ISCC.Source'), SCRIPT.index(call))
        self.assertLess(SCRIPT.index(call), SCRIPT.index("$InstallerHash ="))

    def test_signing_keeps_trust_and_timestamp_checks(self):
        self.assertIn('if ($Signature.Status -ne "Valid")', SCRIPT)
        self.assertIn('if (-not $Signature.TimeStamperCertificate)', SCRIPT)
        self.assertIn('if ($SignPfx)', SCRIPT)


if __name__ == "__main__":
    unittest.main()
