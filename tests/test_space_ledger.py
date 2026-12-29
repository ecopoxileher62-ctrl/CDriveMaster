import json
import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.space_ledger import (
    LEDGER_SCHEMA, record_space_event, summarize_space_ledger
)

class SpaceLedgerTests(unittest.TestCase):
    def test_records_actual_measured_delta_and_logical_bytes_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            payload={"schema":"cache-result.v1","status":"CACHE_EVACUATED_BACKUP_RETAINED",
                     "created_at":"2026-12-28T00:00:00Z","application":"Chrome",
                     "logical_bytes_evacuated":5000,"measured_volume_free_delta":4200}
            result=record_space_event(payload,ledger_path=path)
            self.assertTrue(result["recorded"])
            summary=summarize_space_ledger(path)
            self.assertEqual(summary["successful_net_free_delta_bytes"],4200)
            data=json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["events"][0]["logical_bytes_evacuated"],5000)
            self.assertEqual(data["events"][0]["measured_net_free_delta_bytes"],4200)

    def test_never_substitutes_logical_size_for_missing_measurement(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            record_space_event({"status":"SUCCEEDED","logical_bytes_evacuated":999999},ledger_path=path)
            summary=summarize_space_ledger(path)
            self.assertEqual(summary["successful_net_free_delta_bytes"],0)
            self.assertEqual(summary["unmeasured_event_count"],1)

    def test_deduplicates_replayed_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            payload={"schema":"maintenance.v1","status":"SUCCEEDED",
                     "created_at":"2026-12-28T00:00:00Z","measured_net_free_delta_bytes":123}
            first=record_space_event(payload,action="DISM",ledger_path=path)
            second=record_space_event(payload,action="DISM",ledger_path=path)
            self.assertTrue(first["recorded"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(summarize_space_ledger(path)["event_count"],1)

    def test_failed_event_is_audited_but_not_in_success_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            record_space_event({"status":"FAILED","measured_net_free_delta_bytes":-100},ledger_path=path)
            summary=summarize_space_ledger(path)
            self.assertEqual(summary["event_count"],1)
            self.assertEqual(summary["successful_net_free_delta_bytes"],0)

    def test_negative_success_delta_is_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            record_space_event({"status":"SUCCEEDED","measured_net_free_delta_bytes":-200},ledger_path=path)
            summary=summarize_space_ledger(path)
            self.assertEqual(summary["successful_net_free_delta_bytes"],-200)
            self.assertEqual(summary["successful_negative_delta_bytes"],-200)

    def test_rejects_corrupt_or_unsupported_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            path.write_text('{"schema":"unknown","events":[]}',encoding="utf-8")
            with self.assertRaises(ValueError):
                summarize_space_ledger(path)

    def test_rejects_symlink_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            real=root/"real.json"; real.write_text('{"schema":"%s","events":[]}'%LEDGER_SCHEMA,encoding="utf-8")
            link=root/"link.json"
            try: link.symlink_to(real)
            except (OSError,NotImplementedError): self.skipTest("symlink unavailable")
            with self.assertRaises(ValueError):
                summarize_space_ledger(link)

if __name__=="__main__": unittest.main()
