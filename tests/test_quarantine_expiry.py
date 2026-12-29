import json
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

from cdrivemaster.analysis.temp_quarantine import MANIFEST_SCHEMA
from cdrivemaster.analysis.quarantine_expiry import (
    DEFAULT_RETENTION_DAYS, DELETE_CONFIRM_PREFIX,
    build_quarantine_expiry_plan, permanently_delete_expired_quarantine,
)

class QuarantineExpiryTests(unittest.TestCase):
    def _batch(self, tmp, *, age_days=45, content=b"old-temp"):
        root = Path(tmp) / "Quarantine"
        batch = root / "batch-001"
        batch.mkdir(parents=True)
        stored = batch / "file.tmp"
        stored.write_bytes(content)
        import hashlib
        created = datetime.now(timezone.utc) - timedelta(days=age_days)
        manifest = {
            "schema": MANIFEST_SCHEMA, "batch_id": "batch-001",
            "created_at": created.isoformat(), "source_root": str(Path(tmp)/"Temp"),
            "quarantine_root": str(root),
            "moved_files": [{
                "original_path": str(Path(tmp)/"Temp"/"file.tmp"),
                "quarantined_path": str(stored), "relative_path": "file.tmp",
                "size_bytes": len(content), "mtime": 1.0,
                "sha256": hashlib.sha256(content).hexdigest(),
            }]
        }
        mf = batch/"manifest.json"
        mf.write_text(json.dumps(manifest),encoding="utf-8")
        return root,batch,stored,mf

    def test_plan_is_read_only_and_marks_old_verified_file_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            before=stored.read_bytes()
            plan=build_quarantine_expiry_plan(mf)
            self.assertEqual(plan["eligible_count"],1)
            self.assertEqual(plan["eligible_bytes"],len(before))
            self.assertTrue(plan["read_only"])
            self.assertFalse(plan["permanent_deletion_performed"])
            self.assertEqual(stored.read_bytes(),before)

    def test_minimum_retention_is_30_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,_,mf=self._batch(tmp)
            with self.assertRaises(ValueError):
                build_quarantine_expiry_plan(mf,retention_days=7)

    def test_young_batch_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp,age_days=5)
            plan=build_quarantine_expiry_plan(mf)
            self.assertEqual(plan["eligible_count"],0)
            self.assertIn("保留期",plan["blocked"][0]["reason"])
            self.assertTrue(stored.exists())

    def test_tampered_file_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            stored.write_bytes(b"changed")
            plan=build_quarantine_expiry_plan(mf)
            self.assertEqual(plan["eligible_count"],0)
            self.assertIn("SHA-256",plan["blocked"][0]["reason"])

    def test_missing_hash_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            data=json.loads(mf.read_text())
            del data["moved_files"][0]["sha256"]
            mf.write_text(json.dumps(data))
            plan=build_quarantine_expiry_plan(mf)
            self.assertEqual(plan["eligible_count"],0)
            self.assertIn("缺少 SHA-256",plan["blocked"][0]["reason"])

    def test_wrong_confirmation_does_not_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            with self.assertRaises(PermissionError):
                permanently_delete_expired_quarantine(mf,"YES")
            self.assertTrue(stored.exists())

    def test_expired_batch_requires_exact_batch_confirmation_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            phrase=f"{DELETE_CONFIRM_PREFIX}batch-001"
            result=permanently_delete_expired_quarantine(mf,phrase)
            self.assertEqual(result["deleted_file_count"],1)
            self.assertFalse(stored.exists())
            self.assertTrue(result["permanent_deletion_performed"])
            data=json.loads(mf.read_text())
            self.assertEqual(len(data["moved_files"]),0)
            self.assertEqual(data["deletion_history"][0]["deleted_count"],1)

    def test_hardlinked_file_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,_,stored,mf=self._batch(tmp)
            alias=stored.with_name("alias.tmp")
            try:
                os.link(stored,alias)
            except (OSError,NotImplementedError):
                self.skipTest("hard links unavailable")
            plan=build_quarantine_expiry_plan(mf)
            self.assertEqual(plan["eligible_count"],0)
            self.assertIn("硬链接",plan["blocked"][0]["reason"])

if __name__=="__main__": unittest.main()
