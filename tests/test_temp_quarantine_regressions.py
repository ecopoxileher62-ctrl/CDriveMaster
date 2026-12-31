import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.analysis import temp_quarantine as tq
from cdrivemaster.analysis.temp_cleaner import preview_stale_temp_files
from cdrivemaster.analysis.quarantine_expiry import build_quarantine_expiry_plan, permanently_delete_expired_quarantine


class TempQuarantineRegressions(unittest.TestCase):
    def fixture(self, tmp, name="old.tmp"):
        root = Path(tmp).resolve() / "Temp"
        root.mkdir()
        old = root / name
        old.write_bytes(b"original bytes")
        now = 1_800_000_000
        os.utime(old, (now - 30*86400, now - 30*86400))
        preview = preview_stale_temp_files({"path": str(root), "kind": "USER_TEMP"}, now=now)
        return root, old, preview, now

    def test_manifest_named_file_survives_quarantine_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, old, preview, now = self.fixture(tmp, "manifest.json")
            result = tq.quarantine_stale_temp_files(preview, Path(tmp)/"Q", tq.CONFIRM_TOKEN, now=now)
            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            stored = Path(manifest["moved_files"][0]["quarantined_path"])
            self.assertNotEqual(stored, Path(result["manifest_path"]))
            self.assertEqual(stored.read_bytes(), b"original bytes")
            restored = tq.restore_stale_temp_quarantine(result["manifest_path"], "RESTORE_STALE_TEMP_FILES")
            self.assertEqual(restored["restored_file_count"], 1)
            self.assertEqual(old.read_bytes(), b"original bytes")

    def test_post_move_hash_read_failure_keeps_recovery_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, old, preview, now = self.fixture(tmp)
            real_hash = tq._sha256_file
            def hash_file(path):
                if path != old:
                    raise OSError("simulated post-move read failure")
                return real_hash(path)
            with patch.object(tq, "_sha256_file", side_effect=hash_file):
                result = tq.quarantine_stale_temp_files(preview, Path(tmp)/"Q", tq.CONFIRM_TOKEN, now=now)
            self.assertEqual(result["status"], "PARTIAL")
            self.assertEqual(result["failed_count"], 1)
            restored = tq.restore_stale_temp_quarantine(result["manifest_path"], "RESTORE_STALE_TEMP_FILES")
            self.assertEqual(restored["restored_file_count"], 1)
            self.assertEqual(old.read_bytes(), b"original bytes")

    def test_dotdot_candidate_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, old, preview, now = self.fixture(tmp)
            outside = root.parent / "outside.tmp"
            outside.write_bytes(old.read_bytes())
            os.utime(outside, (old.stat().st_mtime, old.stat().st_mtime))
            preview["candidates"][0]["path"] = str(root / ".." / outside.name)
            result = tq.quarantine_stale_temp_files(preview, Path(tmp)/"Q", tq.CONFIRM_TOKEN, now=now)
            self.assertEqual(result["moved_file_count"], 0)
            self.assertTrue(outside.exists())

    def test_expiry_blocks_dotdot_manifest_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, old, preview, now = self.fixture(tmp)
            result = tq.quarantine_stale_temp_files(preview, Path(tmp)/"Q", tq.CONFIRM_TOKEN, now=now)
            mf = Path(result["manifest_path"])
            data = json.loads(mf.read_text(encoding="utf-8"))
            outside = mf.parent.parent / "outside.tmp"
            outside.write_bytes(b"original bytes")
            data["moved_files"][0]["quarantined_path"] = str(mf.parent / ".." / outside.name)
            data["created_at"] = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
            mf.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(build_quarantine_expiry_plan(mf)["eligible_count"], 0)
            self.assertTrue(outside.exists())

    def test_legacy_manifest_temp_name_is_not_overwritten_by_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, old, preview, now = self.fixture(tmp)
            result = tq.quarantine_stale_temp_files(preview, Path(tmp)/"Q", tq.CONFIRM_TOKEN, now=now)
            mf = Path(result["manifest_path"])
            legacy = mf.with_suffix(".json.tmp")
            legacy.write_bytes(b"legacy payload")
            data = json.loads(mf.read_text(encoding="utf-8"))
            data["created_at"] = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
            mf.write_text(json.dumps(data), encoding="utf-8")
            plan = build_quarantine_expiry_plan(mf)
            deleted = permanently_delete_expired_quarantine(mf, plan["confirmation_phrase"])
            self.assertEqual(deleted["deleted_file_count"], 1)
            self.assertEqual(legacy.read_bytes(), b"legacy payload")
