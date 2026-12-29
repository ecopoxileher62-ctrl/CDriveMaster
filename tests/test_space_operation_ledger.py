import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cdrivemaster.analysis.space_tracking import (
    begin_space_operation, finish_space_operation, append_space_operation
)


class SpaceOperationLedgerTests(unittest.TestCase):
    def test_begin_and_finish_records_observed_not_verified_gain(self):
        before={"schema":"cdrivemaster.space-snapshot.v1","captured_at":"before",
                "root":"C:/","total_bytes":1000,"used_bytes":900,"free_bytes":100,"label":"before"}
        after={"schema":"cdrivemaster.space-snapshot.v1","captured_at":"after",
               "root":"C:/","total_bytes":1000,"used_bytes":700,"free_bytes":300,"label":"after"}
        with patch("cdrivemaster.analysis.space_tracking.capture_space_snapshot",side_effect=[before,after]):
            op=begin_space_operation("C:/",operation_id="test-op",operation_type="cache-clean")
            finished=finish_space_operation(op)
        self.assertEqual(finished["observed_net_free_space_gain_bytes"],200)
        self.assertIsNone(finished["verified_reclaimed_bytes"])
        self.assertEqual(finished["status"],"OBSERVED")

    def test_cannot_finish_twice(self):
        snap={"schema":"cdrivemaster.space-snapshot.v1","captured_at":"x",
              "root":"C:/","total_bytes":1,"used_bytes":1,"free_bytes":0,"label":"x"}
        with patch("cdrivemaster.analysis.space_tracking.capture_space_snapshot",return_value=snap):
            op=begin_space_operation()
        with self.assertRaises(ValueError):
            finish_space_operation({**op,"status":"OBSERVED","after":snap})

    def test_append_rejects_duplicate_operation_id(self):
        op={"schema":"cdrivemaster.space-operation.v1","operation_id":"same","status":"IN_PROGRESS"}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ops.json"
            append_space_operation(op,path)
            with self.assertRaises(ValueError):
                append_space_operation(op,path)

    def test_corrupt_history_not_overwritten(self):
        op={"schema":"cdrivemaster.space-operation.v1","operation_id":"new","status":"IN_PROGRESS"}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ops.json";path.write_text("{broken")
            with self.assertRaises(ValueError):
                append_space_operation(op,path)
            self.assertEqual(path.read_text(),"{broken")


if __name__=="__main__":unittest.main()
