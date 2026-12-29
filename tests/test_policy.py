import unittest
from cdrivemaster.cleaning.policy import classify_candidate, review_candidate_report

class PolicyTests(unittest.TestCase):
    def test_chat_database_is_protected(self):
        x = classify_candidate(r"C:\Users\A\Documents\WeChat Files\wxid\db_storage\message.db", 100)
        self.assertEqual(x.decision, "PROTECTED")

    def test_cache_is_review_not_auto_delete(self):
        x = classify_candidate(r"C:\Users\A\AppData\Local\Google\Chrome\User Data\Default\Cache\data_1", 200)
        self.assertEqual(x.decision, "REVIEW_CACHE")

    def test_temp_is_review_not_auto_delete(self):
        x = classify_candidate(r"C:\Users\A\AppData\Local\Temp\a.tmp", 20)
        self.assertEqual(x.decision, "REVIEW_TEMP")

    def test_unknown_is_manual(self):
        x = classify_candidate(r"D:\misc\important.bin", 1)
        self.assertEqual(x.decision, "MANUAL_REVIEW")

    def test_report_has_no_delete_capability(self):
        report = review_candidate_report({"candidates": [
            {"path": r"C:\Users\A\AppData\Local\Temp\a.tmp", "size_bytes": 12}
        ]})
        self.assertTrue(report["read_only"])
        self.assertFalse(report["deletion_performed"])
        self.assertNotIn("delete", str(report).lower().replace("deletion_performed", ""))

if __name__ == "__main__":
    unittest.main()
