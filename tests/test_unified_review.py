import unittest
from cdrivemaster.analysis.unified_review import build_unified_review_report

class UnifiedReviewTests(unittest.TestCase):
    def test_deduplicates_windows_paths_case_insensitively(self):
        result = build_unified_review_report(
            {"candidates":[{"path":r"C:\Cache\A.bin","category":"Chrome缓存","size_bytes":100,"risk":"中"}]},
            {"files":[{"path":r"c:\cache\a.BIN","name":"A.bin","size_bytes":100,"risk":"高","group":"用户/应用数据"}]},
            {"items":[]},
        )
        self.assertEqual(result["exact_file_count"],1)
        self.assertEqual(result["unique_exact_file_logical_bytes"],100)
        self.assertEqual(result["duplicate_path_evidence_skipped"],1)
        self.assertEqual(result["items"][0]["risk"],"高")

    def test_distinct_files_are_summed_once(self):
        result = build_unified_review_report(
            {"candidates":[
                {"path":r"C:\Cache\a","category":"Cache","size_bytes":100},
                {"path":r"C:\Cache\b","category":"Cache","size_bytes":200},
            ]},
            {"files":[{"path":r"C:\Users\A\Downloads\installer.iso","name":"installer.iso","size_bytes":500,"risk":"中"}]},
            {"items":[]},
        )
        self.assertEqual(result["exact_file_count"],3)
        self.assertEqual(result["unique_exact_file_logical_bytes"],800)

    def test_action_queue_without_exact_path_is_qualitative_only(self):
        result = build_unified_review_report(
            {"candidates":[]}, {"files":[]},
            {"items":[{"title":"Windows 组件存储维护","source":"DISM","risk":"中","bytes_upper_bound":999999}]},
        )
        self.assertEqual(result["qualitative_action_count"],1)
        self.assertIsNone(result["items"][0]["size_bytes"])
        self.assertEqual(result["unique_exact_file_logical_bytes"],0)

    def test_parent_directory_aggregates_are_not_added(self):
        result = build_unified_review_report(
            {"candidate_bytes":1000000,"candidates":[
                {"path":r"C:\Cache\one.bin","category":"Cache","size_bytes":100}
            ]},
            {"groups":{"all":{"logical_bytes":1000000}},"files":[]},
            {"items":[]},
        )
        self.assertEqual(result["unique_exact_file_logical_bytes"],100)

    def test_no_execution_permission_is_granted(self):
        result = build_unified_review_report({"candidates":[]},{"files":[]},{"items":[]})
        self.assertTrue(result["read_only"])
        self.assertFalse(result["execution_performed"])
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["verified_reclaim_bytes"],0)

    def test_limit_applies_after_deduplication(self):
        candidates=[{"path":fr"C:\Cache\{i}.bin","category":"Cache","size_bytes":i} for i in range(10)]
        result=build_unified_review_report({"candidates":candidates},{"files":[]},{"items":[]},limit=3)
        self.assertEqual(result["item_count"],3)
        self.assertEqual(result["exact_file_count"],10)

if __name__=="__main__": unittest.main()
