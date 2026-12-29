import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.space_tracking import (
    capture_space_snapshot, save_space_snapshot, compare_space_snapshots, compare_history
)

class SpaceTrackingTests(unittest.TestCase):
    def make(self, free, root="C:/"):
        return {"schema":"cdrivemaster.space-snapshot.v1","root":root,
                "total_bytes":1000,"used_bytes":1000-free,"free_bytes":free,"label":"test"}

    def test_computes_net_free_space_delta(self):
        result=compare_space_snapshots(self.make(100),self.make(350))
        self.assertEqual(result["free_space_delta_bytes"],250)
        self.assertEqual(result["observed_net_free_space_gain_bytes"],250)
        self.assertIsNone(result["verified_reclaimed_bytes"])
        self.assertEqual(result["attribution_status"],"UNATTRIBUTED_VOLUME_LEVEL_CHANGE")
        self.assertIn("不能单独归因",result["attribution"])

    def test_rejects_different_volumes(self):
        with self.assertRaises(ValueError):
            compare_space_snapshots(self.make(100,"C:/"),self.make(200,"D:/"))

    def test_saves_and_compares_history(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"history.json"
            save_space_snapshot(self.make(100),p)
            save_space_snapshot(self.make(250),p)
            result=compare_history(p)
            self.assertEqual(result["free_space_delta_bytes"],150)

    def test_corrupt_history_not_overwritten(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"history.json"
            p.write_text("{broken",encoding="utf-8")
            with self.assertRaises(ValueError):
                save_space_snapshot(self.make(100),p)
            self.assertEqual(p.read_text(encoding="utf-8"),"{broken")

if __name__=="__main__": unittest.main()
