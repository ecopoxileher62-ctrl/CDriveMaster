import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.wer_quarantine import (
    preview_old_wer_reports, quarantine_old_wer_reports, restore_wer_quarantine,
    CONFIRM_TOKEN, WER_RELATIVE_TARGETS
)

class WerQuarantineTests(unittest.TestCase):
    def _fixture(self, root):
        queue=root/WER_RELATIVE_TARGETS[0][1]
        archive=root/WER_RELATIVE_TARGETS[1][1]
        queue.mkdir(parents=True); archive.mkdir(parents=True)
        old=queue/"Report1"/"report.wer"; old.parent.mkdir()
        old.write_bytes(b"old-report")
        recent=archive/"Report2"/"report.wer"; recent.parent.mkdir()
        recent.write_bytes(b"recent-report")
        now=1_800_000_000
        import os
        os.utime(old,(now-200*86400,now-200*86400))
        os.utime(recent,(now-10*86400,now-10*86400))
        return old,recent,now

    def test_preview_only_old_wer_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Windows"; root.mkdir()
            old,recent,now=self._fixture(root)
            q=Path(tmp)/"Quarantine"/"WER"
            report=preview_old_wer_reports(root,q,now=now)
            self.assertEqual(report["candidate_count"],1)
            self.assertEqual(report["candidate_logical_bytes"],len(b"old-report"))
            self.assertTrue(old.exists()); self.assertTrue(recent.exists())

    def test_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Windows"; root.mkdir(); self._fixture(root)
            q=Path(tmp)/"Quarantine"/"WER"
            preview=preview_old_wer_reports(root,q,now=1_800_000_000)
            with self.assertRaises(PermissionError):
                quarantine_old_wer_reports(preview)

    def test_quarantine_and_restore_are_reversible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Windows"; root.mkdir()
            old,recent,now=self._fixture(root)
            q=Path(tmp)/"Quarantine"/"WER"
            preview=preview_old_wer_reports(root,q,now=now)
            result=quarantine_old_wer_reports(preview,CONFIRM_TOKEN,now=now)
            self.assertEqual(result["moved_file_count"],1)
            self.assertFalse(old.exists()); self.assertTrue(recent.exists())
            restored=restore_wer_quarantine(result["manifest_path"],"RESTORE_WER_REPORTS")
            self.assertEqual(restored["restored_file_count"],1)
            self.assertTrue(old.exists()); self.assertTrue(recent.exists())

    def test_restore_does_not_overwrite_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Windows"; root.mkdir()
            old,recent,now=self._fixture(root)
            q=Path(tmp)/"Quarantine"/"WER"
            preview=preview_old_wer_reports(root,q,now=now)
            result=quarantine_old_wer_reports(preview,CONFIRM_TOKEN,now=now)
            old.parent.mkdir(parents=True,exist_ok=True); old.write_text("new")
            restored=restore_wer_quarantine(result["manifest_path"],"RESTORE_WER_REPORTS")
            self.assertEqual(restored["restored_file_count"],0)
            self.assertEqual(len(restored["conflicts"]),1)
            self.assertEqual(old.read_text(),"new")

    def test_incomplete_preview_blocks_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Windows"; root.mkdir()
            q=Path(tmp)/"Quarantine"/"WER"
            preview=preview_old_wer_reports(root,q,now=1_800_000_000,max_entries=0)
            preview["errors"]=1
            with self.assertRaises(RuntimeError):
                quarantine_old_wer_reports(preview,CONFIRM_TOKEN)

    def test_rejects_too_short_retention(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaises(ValueError):
                preview_old_wer_reports(root,root/"q",min_age_days=1)

if __name__=="__main__":unittest.main()
