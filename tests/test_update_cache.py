import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cdrivemaster.analysis.update_cache import build_update_cache_report, _measure_tree

class UpdateCacheTests(unittest.TestCase):
    def test_measures_only_download_folder(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            target=root/"SoftwareDistribution"/"Download"
            target.mkdir(parents=True)
            (target/"a.bin").write_bytes(b"x"*123)
            (root/"SoftwareDistribution"/"DataStore").mkdir()
            (root/"SoftwareDistribution"/"DataStore"/"db.edb").write_bytes(b"y"*999)
            report=build_update_cache_report(str(root))
            self.assertEqual(report["measurement"]["bytes"],123)
            self.assertTrue(report["read_only"])
            self.assertFalse(report["cleanup_enabled"])

    def test_missing_directory_is_zero(self):
        with tempfile.TemporaryDirectory() as t:
            report=build_update_cache_report(t)
            self.assertFalse(report["exists"])
            self.assertEqual(report["measurement"]["bytes"],0)

if __name__=="__main__": unittest.main()
