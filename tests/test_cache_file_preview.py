import unittest
from cdrivemaster.analysis.cache_file_preview import summarize_cache_file_preview


def plan(rows, *, capacity=True, rejected=None):
    return {
        "schema": "cdrivemaster.cache-cleanup-plan.v1",
        "application": "Browser Cache",
        "source": "C:/Cache",
        "file_count": len(rows),
        "total_bytes": sum(x["size_bytes"] for x in rows),
        "manifest": rows,
        "capacity_ok": capacity,
        "rejected": rejected or [],
    }


class CacheFilePreviewTests(unittest.TestCase):
    def test_summarizes_exact_inventory_without_claiming_verified_reclaim(self):
        rows = [
            {"relative_path": "Cache/a.bin", "size_bytes": 100, "mtime_ns": 10, "sha256": "a"*64},
            {"relative_path": "Code Cache/b.js", "size_bytes": 300, "mtime_ns": 20, "sha256": "b"*64},
            {"relative_path": "GPUCache/c", "size_bytes": 50, "mtime_ns": 15, "sha256": "c"*64},
        ]
        result = summarize_cache_file_preview(plan(rows))
        self.assertEqual(result["file_count"], 3)
        self.assertEqual(result["logical_bytes_in_manifest"], 450)
        self.assertEqual(result["bytes_by_extension"][".bin"], 100)
        self.assertEqual(result["bytes_by_extension"][".js"], 300)
        self.assertEqual(result["largest_files"][0]["size_bytes"], 300)
        self.assertEqual(result["candidate_reclaim_upper_bound_bytes"], 450)
        self.assertEqual(result["verified_reclaim_bytes"], 0)
        self.assertFalse(result["execution_authorized"])

    def test_capacity_failure_blocks_candidate_upper_bound(self):
        rows = [{"relative_path": "a.tmp", "size_bytes": 10, "mtime_ns": 10, "sha256": "a"}]
        result = summarize_cache_file_preview(plan(rows, capacity=False))
        self.assertEqual(result["status"], "BLOCKED_OR_EMPTY")
        self.assertEqual(result["candidate_reclaim_upper_bound_bytes"], 0)

    def test_rejected_inventory_blocks_candidate_upper_bound(self):
        rows = [{"relative_path": "a.tmp", "size_bytes": 10, "mtime_ns": 10, "sha256": "a"}]
        result = summarize_cache_file_preview(plan(rows, rejected=[{"path": "bad", "reason": "link"}]))
        self.assertEqual(result["rejected_count"], 1)
        self.assertEqual(result["candidate_reclaim_upper_bound_bytes"], 0)

    def test_missing_hash_blocks_candidate_upper_bound(self):
        rows = [{"relative_path": "a.tmp", "size_bytes": 10, "mtime_ns": 10}]
        result = summarize_cache_file_preview(plan(rows))
        self.assertFalse(result["sha256_complete"])
        self.assertEqual(result["candidate_reclaim_upper_bound_bytes"], 0)

    def test_path_traversal_is_rejected(self):
        rows = [{"relative_path": "../outside.bin", "size_bytes": 10, "mtime_ns": 10, "sha256": "a"}]
        with self.assertRaises(ValueError):
            summarize_cache_file_preview(plan(rows))

    def test_manifest_aggregate_mismatch_is_rejected(self):
        rows = [{"relative_path": "a.bin", "size_bytes": 10, "mtime_ns": 10, "sha256": "a"}]
        payload = plan(rows)
        payload["total_bytes"] = 99
        with self.assertRaises(ValueError):
            summarize_cache_file_preview(payload)


if __name__ == "__main__":
    unittest.main()
