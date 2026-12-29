import unittest
from pathlib import Path


class MainNavigationGroupingTests(unittest.TestCase):
    def test_main_window_uses_four_primary_task_areas(self):
        source = (Path(__file__).parents[1] / "src/cdrivemaster/gui.py").read_text(encoding="utf-8")
        for label in ("① 体检", "② 瘦身", "③ 系统治理", "④ 恢复与迁移"):
            self.assertIn(label, source)
        self.assertIn('health_notebook.add(category_tab, text="空间占用")', source)
        self.assertIn('slimming_notebook.add(opportunity_tab, text="优先建议")', source)
        self.assertIn('system_notebook.add(system_governance_tab, text="系统空间治理")', source)
        self.assertIn('recovery_notebook.add(quarantine_tab, text="隔离与恢复")', source)


if __name__ == "__main__":
    unittest.main()
