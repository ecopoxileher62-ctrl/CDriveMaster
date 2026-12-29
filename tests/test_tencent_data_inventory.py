import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.tencent_data import (
    build_tencent_data_inventory, discover_tencent_data_roots
)

class TencentDataInventoryTests(unittest.TestCase):
    def test_classifies_wechat_account_data_without_reading_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "WeChat Files"
            account = root / "wxid_demo"
            (account / "FileStorage" / "Image").mkdir(parents=True)
            (account / "FileStorage" / "Video").mkdir(parents=True)
            (account / "FileStorage" / "File").mkdir(parents=True)
            (account / "FileStorage" / "MsgAttach").mkdir(parents=True)
            (account / "Msg").mkdir()
            (account / "FileStorage" / "Image" / "photo.jpg").write_bytes(b"12345")
            (account / "FileStorage" / "Video" / "clip.mp4").write_bytes(b"1234567")
            (account / "FileStorage" / "File" / "contract.pdf").write_bytes(b"123")
            (account / "FileStorage" / "MsgAttach" / "attachment.bin").write_bytes(b"1234")
            (account / "Msg" / "message.db").write_bytes(b"123456")
            report = build_tencent_data_inventory([
                {"application": "微信", "path": str(root), "note": "test"}
            ])
            by_category = {x["category"]: x for x in report["findings"]}
            self.assertEqual(by_category["图片与缩略图"]["logical_bytes"], 5)
            self.assertEqual(by_category["视频与视频缓存"]["logical_bytes"], 7)
            self.assertEqual(by_category["文件与聊天附件"]["logical_bytes"], 7)
            self.assertEqual(by_category["聊天记录与数据库"]["logical_bytes"], 6)
            self.assertTrue(report["read_only"])
            self.assertFalse(report["cleanup_authorized"])
            self.assertEqual(report["files_opened_or_read"], 0)

    def test_deduplicates_same_account_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            account = Path(tmp) / "wxid_demo"
            account.mkdir()
            (account / "cache.tmp").write_bytes(b"abc")
            roots = [
                {"application": "微信", "path": str(account), "note": "one"},
                {"application": "微信", "path": str(account), "note": "duplicate"},
            ]
            report = build_tencent_data_inventory(roots)
            self.assertEqual(report["totals"]["file_count"], 1)
            self.assertEqual(report["totals"]["logical_bytes"], 3)

    def test_reparse_points_are_not_traversed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            account = root / "account"
            real = root / "real"
            account.mkdir()
            real.mkdir()
            (real / "private.jpg").write_bytes(b"secret")
            try:
                (account / "linked").symlink_to(real, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink unavailable")
            report = build_tencent_data_inventory([
                {"application": "QQ", "path": str(account), "note": "test"}
            ])
            self.assertEqual(report["totals"]["file_count"], 0)

    def test_entry_limit_marks_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            account = Path(tmp) / "account"
            account.mkdir()
            for i in range(5):
                (account / f"{i}.bin").write_bytes(b"x")
            report = build_tencent_data_inventory([
                {"application": "QQ", "path": str(account), "note": "test"}
            ], max_entries=2)
            self.assertTrue(report["truncated"])
            self.assertFalse(report["cleanup_authorized"])

    def test_discovery_uses_explicit_profile_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            user = Path(tmp) / "user"
            docs = user / "Documents"
            (docs / "WeChat Files").mkdir(parents=True)
            (docs / "Tencent Files").mkdir()
            local = user / "AppData" / "Local"
            roaming = user / "AppData" / "Roaming"
            local.mkdir(parents=True)
            roaming.mkdir(parents=True)
            roots = discover_tencent_data_roots({
                "USERPROFILE": str(user),
                "LOCALAPPDATA": str(local),
                "APPDATA": str(roaming),
            })
            self.assertEqual({x["application"] for x in roots}, {"微信", "QQ"})
            self.assertEqual(len(roots), 2)

if __name__ == "__main__":
    unittest.main()
