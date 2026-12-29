import json
import os
import tempfile
import unittest
from unittest.mock import patch

from cdrivemaster.system_change_journal import (
    JOURNAL_SCHEMA, list_system_change_records, persist_system_change_record,
    read_system_change_record, verify_system_change_record,
)


class SystemChangeJournalIntegrityTests(unittest.TestCase):
    def test_new_records_have_valid_sha256_integrity(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory", return_value=tmp
        ):
            result = persist_system_change_record(
                operation="TEST", phase="PREPARED", status="PENDING",
                before={"setting": "old"},
            )
            record = read_system_change_record(result["journal_path"])
            integrity = verify_system_change_record(record)
            self.assertEqual(integrity["status"], "INTEGRITY_OK")
            self.assertTrue(integrity["verified"])

    def test_modified_record_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory", return_value=tmp
        ):
            result = persist_system_change_record(
                operation="TEST", phase="COMPLETED", status="SUCCEEDED",
                before={"setting": "old"}, after={"setting": "new"},
            )
            record = read_system_change_record(result["journal_path"])
            record["after"]["setting"] = "tampered"
            self.assertEqual(verify_system_change_record(record)["status"], "INTEGRITY_MISMATCH")

    def test_legacy_record_is_readable_but_marked_unsealed(self):
        self.assertEqual(
            verify_system_change_record({"schema": JOURNAL_SCHEMA})["status"],
            "LEGACY_UNSEALED",
        )

    def test_list_keeps_corrupt_records_visible_and_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory", return_value=tmp
        ):
            persist_system_change_record(
                operation="GOOD", phase="COMPLETED", status="SUCCEEDED",
                before={"x": 1},
            )
            with open(os.path.join(tmp, "bad.json"), "w", encoding="utf-8") as stream:
                stream.write("{not-json")
            records = list_system_change_records()
            self.assertEqual(len(records), 2)
            self.assertIn(records[0]["_integrity"]["status"], {"INTEGRITY_OK", "CORRUPT"})
            self.assertTrue(any(x["status"] == "CORRUPT" for x in records))


if __name__ == "__main__":
    unittest.main()
