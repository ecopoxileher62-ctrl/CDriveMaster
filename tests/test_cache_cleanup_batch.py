import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.cache_batch import build_cache_cleanup_batch_plan, execute_cache_cleanup_batch
class CacheCleanupBatchTests(unittest.TestCase):
    def test_all_items_must_pass_preflight(self):
        def builder(candidate,target):
            return {"source":candidate["path"],"capacity_ok":candidate["ok"],"rejected":[],
                    "file_count":2,"total_bytes":20}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); rows=[]
            for name,ok in [("one",True),("two",False)]:
                p=root/name;p.mkdir();rows.append({"path":str(p),"ok":ok})
            plan=build_cache_cleanup_batch_plan(rows,str(root),plan_builder=builder)
        self.assertFalse(plan["ready"]);self.assertEqual(len(plan["errors"]),1)
    def test_duplicate_source_blocks_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"cache";p.mkdir();row={"path":str(p)}
            plan=build_cache_cleanup_batch_plan([row,row],tmp,plan_builder=lambda c,t:{
                "source":c["path"],"capacity_ok":True,"rejected":[]})
        self.assertFalse(plan["ready"]);self.assertIn("重复源目录",plan["errors"][0]["reason"])
    def test_execute_requires_confirmation(self):
        with self.assertRaises(PermissionError):
            execute_cache_cleanup_batch({"schema":"x","ready":True,"plans":[{}],"item_count":1},
                                         executor=lambda p,c:{"status":"SUCCEEDED"})
    def test_stop_after_first_partial_item(self):
        calls=[];plans=[{"source":"A"},{"source":"B"},{"source":"C"}]
        batch={"schema":"cdrivemaster.cache-cleanup-batch-plan.v1","ready":True,"plans":plans,"item_count":3}
        def executor(plan,confirm):
            calls.append(plan["source"]);return {"status":"PARTIAL"}
        result=execute_cache_cleanup_batch(batch,confirm=True,executor=executor)
        self.assertEqual(calls,["A"]);self.assertEqual(result["status"],"FAILED")
        self.assertEqual(result["remaining_count"],2)
    def test_success_processes_sequentially(self):
        calls=[];batch={"schema":"cdrivemaster.cache-cleanup-batch-plan.v1","ready":True,
                        "plans":[{"source":"A"},{"source":"B"}],"item_count":2}
        def executor(plan,confirm):
            calls.append((plan["source"],confirm));return {"status":"SUCCEEDED"}
        result=execute_cache_cleanup_batch(batch,confirm=True,executor=executor)
        self.assertEqual(calls,[("A",True),("B",True)])
        self.assertEqual(result["status"],"SUCCEEDED");self.assertEqual(result["succeeded_count"],2)
if __name__=="__main__":unittest.main()
