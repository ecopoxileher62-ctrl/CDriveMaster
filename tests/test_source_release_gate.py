import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.release_gate import (
    build_source_release_review, HEALTH_SCHEMA, RESTORE_SCHEMA
)

class SourceReleaseGateTests(unittest.TestCase):
    def _evidence(self, root):
        source=root/"source"
        target=root/"target"
        restored=root/"restored"
        source.mkdir(); target.mkdir(); restored.mkdir()
        return (
            {
                "ready_for_manual_release_review": True,
                "source_deleted": False,
                "deletion_authorized": False,
                "different_volume": True,
                "source": str(source),
                "staging_directory": str(target),
            },
            {
                "schema": HEALTH_SCHEMA,
                "status": "PASS",
                "application_id": "sample-app",
                "adapter_id": "sample-app-health-v1",
                "application_version": "1.2.3",
                "source": str(source),
                "tested_target": str(target),
                "checks": [{"name":"launch","status":"PASS","evidence":"process started and exited cleanly"}],
            },
            {
                "schema": RESTORE_SCHEMA,
                "status": "PASS",
                "source": str(source),
                "restored_to": str(restored),
                "files_verified": 1,
                "hashes_verified": True,
            },
        )

    def test_complete_evidence_waits_for_explicit_user_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=self._evidence(Path(tmp))
            report=build_source_release_review(*evidence,reviewed_by_user=False)
            self.assertTrue(report["evidence_complete"])
            self.assertEqual(report["status"],"EVIDENCE_COMPLETE_AWAITING_USER_REVIEW")
            self.assertFalse(report["deletion_authorized"])
            self.assertFalse(report["source_deleted"])

    def test_explicit_review_only_makes_it_eligible_for_separate_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=self._evidence(Path(tmp))
            report=build_source_release_review(*evidence,reviewed_by_user=True)
            self.assertTrue(report["eligible_for_separate_release_transaction"])
            self.assertFalse(report["deletion_authorized"])
            self.assertFalse(report["path_switched"])

    def test_failed_health_check_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            evidence[1]["checks"][0]["status"]="FAIL"
            report=build_source_release_review(*evidence,reviewed_by_user=True)
            self.assertFalse(report["eligible_for_separate_release_transaction"])
            self.assertTrue(any("健康报告" in x for x in report["blockers"]))

    def test_wrong_tested_target_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            evidence[1]["tested_target"]="Z:/wrong"
            report=build_source_release_review(*evidence)
            self.assertFalse(report["evidence_complete"])

    def test_missing_restore_hash_proof_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            evidence[2]["hashes_verified"]=False
            report=build_source_release_review(*evidence)
            self.assertFalse(report["evidence_complete"])

    def test_reverification_failure_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            evidence[0]["ready_for_manual_release_review"]=False
            report=build_source_release_review(*evidence)
            self.assertFalse(report["evidence_complete"])

    def test_restore_directory_inside_source_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            nested=Path(evidence[0]["source"])/"restore"
            nested.mkdir()
            evidence[2]["restored_to"]=str(nested)
            report=build_source_release_review(*evidence)
            self.assertFalse(report["evidence_complete"])

    def test_empty_health_checks_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence=list(self._evidence(Path(tmp)))
            evidence[1]["checks"]=[]
            report=build_source_release_review(*evidence)
            self.assertFalse(report["evidence_complete"])

if __name__=="__main__":
    unittest.main()
