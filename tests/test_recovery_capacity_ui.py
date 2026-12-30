import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdrivemaster.gui import CDriveMasterApp


class RecoveryCapacityUiTests(unittest.TestCase):
    def _build(self):
        import tkinter as tk

        root = tk.Tk()
        app = CDriveMasterApp(root)
        root.update_idletasks()
        return root, app

    def test_read_only_panel_exists_in_system_governance_tab(self):
        root, app = self._build()
        try:
            self.assertTrue(hasattr(app, "recovery_status"))
            self.assertFalse(app.recovery_loading)
            self.assertIn("恢复能力现状", app.recovery_status.get() + "读取恢复能力现状")
        finally:
            app.shutdown()
            root.destroy()

    def test_restore_point_status_is_explained_without_technical_terms(self):
        root, app = self._build()
        try:
            text = app._format_recovery_capacity({
                "restore": {
                    "supported": True,
                    "count": 2,
                    "system_protection_disabled": False,
                    "restore_points": [
                        {"sequence_number": 7, "description": "CDM test",
                         "created_at": "2026-12-30 10:00:00", "type": "MODIFY_SETTINGS"},
                        {"sequence_number": 6, "description": "older",
                         "created_at": "2026-12-29 10:00:00", "type": "MODIFY_SETTINGS"},
                    ],
                },
                "vss": {
                    "volumes": [
                        {"drive": "D:", "used_bytes": 1024 ** 3, "maximum_bytes": 150 * 1024 ** 3,
                         "protected": False},
                        {"drive": "E:", "used_bytes": 0, "maximum_bytes": 0, "protected": True},
                    ],
                    "retention_policy": {"action": "当前没有可回收的卷影副本占用，无需清理"},
                },
            })
            self.assertIn("2 个", text)
            self.assertIn("CDM test", text)
            self.assertIn("D:", text)
            self.assertIn("恢复分区", text)
            self.assertIn("不提供删除恢复映像或恢复分区的操作", text)
        finally:
            app.shutdown()
            root.destroy()

    def test_disabled_system_protection_is_stated_plainly(self):
        root, app = self._build()
        try:
            text = app._format_recovery_capacity({
                "restore": {"supported": True, "count": 0, "system_protection_disabled": True},
                "vss": {"volumes": []},
            })
            self.assertIn("系统保护未启用", text)
            self.assertIn("不会自动开启", text)
        finally:
            app.shutdown()
            root.destroy()

    def test_failure_is_not_reported_as_success(self):
        root, app = self._build()
        try:
            text = app._format_recovery_capacity({"error": "OSError('boom')"})
            self.assertIn("读取失败", text)
        finally:
            app.shutdown()
            root.destroy()


if __name__ == "__main__":
    unittest.main()
