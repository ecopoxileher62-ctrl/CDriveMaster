import json
import os
import tempfile
import unittest
from unittest.mock import patch

from cdrivemaster.system_change_journal import (
    JOURNAL_SCHEMA, persist_system_change_record, read_system_change_record,
)


class SystemChangeJournalTests(unittest.TestCase):
    def test_atomic_record_can_be_read_back(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory",
            return_value=tmp,
        ):
            result = persist_system_change_record(
                operation="TEST", phase="PREPARED", status="PENDING",
                before={"original": "state"}, details={"explicit_confirmation": True},
            )
            self.assertTrue(result["persisted"])
            self.assertTrue(os.path.isfile(result["journal_path"]))
            record = read_system_change_record(result["journal_path"])
            self.assertEqual(record["schema"], JOURNAL_SCHEMA)
            self.assertEqual(record["before"]["original"], "state")
            self.assertFalse(os.path.exists(result["journal_path"] + ".tmp"))

    def test_existing_record_is_updated_in_place(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory",
            return_value=tmp,
        ):
            first = persist_system_change_record(
                operation="TEST", phase="PREPARED", status="PENDING",
                before={"x": 1},
            )
            second = persist_system_change_record(
                operation="TEST", phase="COMPLETED", status="SUCCEEDED",
                before={"x": 1}, after={"x": 2}, record_id=first["record_id"],
            )
            self.assertEqual(first["journal_path"], second["journal_path"])
            record = read_system_change_record(second["journal_path"])
            self.assertEqual(record["status"], "SUCCEEDED")
            self.assertEqual(record["after"]["x"], 2)

    def test_unknown_schema_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.json")
            with open(path, "w", encoding="utf-8") as stream:
                json.dump({"schema": "unknown"}, stream)
            with self.assertRaises(ValueError):
                read_system_change_record(path)


if __name__ == "__main__":
    unittest.main()
