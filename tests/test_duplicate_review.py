import sys, unittest, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support_paths import clean_temp_dir
from cdrivemaster.analysis.duplicate_review import build_duplicate_keeper_review

class DuplicateKeeperReviewTests(unittest.TestCase):
    def make_report(self, root, names=("one.zip","two.zip")):
        content=b"identical archive bytes"
        files=[]
        for name in names:
            p=root/name; p.write_bytes(content); st=p.stat()
            files.append({"path":str(p),"size_bytes":len(content),"mtime_ns":st.st_mtime_ns,
                          "device":st.st_dev,"inode":st.st_ino,"nlink":st.st_nlink})
        return {"schema":"cdrivemaster.duplicate-report.v1","read_only":True,"truncated":False,
                "created_at":"test","duplicate_groups":[{"sha256":hashlib.sha256(content).hexdigest(),
                "size_each_bytes":len(content),"file_count":len(files),"files":files}]}
    def test_generates_non_executable_plan(self):
        with clean_temp_dir() as tmp:
            report=self.make_report(Path(tmp))
            plan=build_duplicate_keeper_review(report,0,0)
            self.assertEqual(plan["keeper"]["path"],report["duplicate_groups"][0]["files"][0]["path"])
            self.assertEqual(len(plan["review_candidates"]),1)
            self.assertFalse(plan["deletion_authorized"])
            self.assertFalse(plan["execution_enabled"])
    def test_truncated_report_blocked(self):
        with clean_temp_dir() as tmp:
            report=self.make_report(Path(tmp)); report["truncated"]=True
            with self.assertRaises(RuntimeError): build_duplicate_keeper_review(report,0,0)
    def test_changed_file_blocked(self):
        with clean_temp_dir() as tmp:
            report=self.make_report(Path(tmp))
            Path(report["duplicate_groups"][0]["files"][1]["path"]).write_bytes(b"changed")
            with self.assertRaises(RuntimeError): build_duplicate_keeper_review(report,0,0)
    def test_wrong_digest_blocked(self):
        with clean_temp_dir() as tmp:
            report=self.make_report(Path(tmp)); report["duplicate_groups"][0]["sha256"]="0"*64
            with self.assertRaises(RuntimeError): build_duplicate_keeper_review(report,0,0)
    def test_protected_appdata_copy_excluded(self):
        with clean_temp_dir() as tmp:
            root=Path(tmp); protected=root/"AppData"/"Local"; protected.mkdir(parents=True)
            content=b"same"; a=root/"a.zip"; b=protected/"b.zip"; a.write_bytes(content); b.write_bytes(content)
            files=[]
            for p in (a,b):
                st=p.stat(); files.append({"path":str(p),"size_bytes":len(content),"mtime_ns":st.st_mtime_ns,
                    "device":st.st_dev,"inode":st.st_ino,"nlink":st.st_nlink})
            import hashlib
            report={"schema":"cdrivemaster.duplicate-report.v1","read_only":True,"truncated":False,
                "duplicate_groups":[{"sha256":hashlib.sha256(content).hexdigest(),"size_each_bytes":len(content),
                "file_count":2,"files":files}]}
            plan=build_duplicate_keeper_review(report,0,0)
            self.assertEqual(len(plan["excluded_candidates"]),1)
            self.assertEqual(len(plan["review_candidates"]),0)
    def test_invalid_selection_rejected(self):
        with clean_temp_dir() as tmp:
            report=self.make_report(Path(tmp))
            with self.assertRaises(IndexError): build_duplicate_keeper_review(report,0,8)

if __name__=="__main__": unittest.main()
