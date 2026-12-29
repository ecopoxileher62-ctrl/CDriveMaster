import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cdrivemaster.analysis.update_cache import build_update_cache_report, _measure_tree


def stopped_service(name):
    return {"name": name, "status": "QUERY_OK", "state": "STOPPED", "read_only": True}


def no_pending_reboot():
    return {"status": "CHECKED", "pending": False, "indicators": []}


class UpdateCacheTests(unittest.TestCase):
    def test_measures_only_download_folder(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            target=root/"SoftwareDistribution"/"Download"
            target.mkdir(parents=True)
            (target/"a.bin").write_bytes(b"x"*123)
            (root/"SoftwareDistribution"/"DataStore").mkdir()
            (root/"SoftwareDistribution"/"DataStore"/"db.edb").write_bytes(b"y"*999)
            report=build_update_cache_report(str(root),service_query=stopped_service,
                                             pending_reboot_query=no_pending_reboot)
            self.assertEqual(report["measurement"]["bytes"],123)
            self.assertTrue(report["read_only"])
            self.assertFalse(report["cleanup_enabled"])

    def test_missing_directory_is_zero(self):
        with tempfile.TemporaryDirectory() as t:
            report=build_update_cache_report(t,service_query=stopped_service,
                                             pending_reboot_query=no_pending_reboot)
            self.assertFalse(report["exists"])
            self.assertEqual(report["measurement"]["bytes"],0)

if __name__=="__main__": unittest.main()
