import unittest
from pathlib import Path
import cdrivemaster.gui as gui


class SpaceTrackingUiContractTests(unittest.TestCase):
    def test_toolbar_callbacks_exist(self):
        source = Path(gui.__file__).read_text(encoding="utf-8")
        self.assertIn('command=self.capture_baseline', source)
        self.assertIn('command=self.compare_baseline', source)
        self.assertIn('def capture_baseline(self):', source)
        self.assertIn('def compare_baseline(self):', source)

    def test_compare_ui_uses_history_comparison(self):
        source = Path(gui.__file__).read_text(encoding="utf-8")
        self.assertIn('compare_history(self.history_path, root="C:/")', source)
        self.assertIn('不能单独证明由某项清理操作造成', source)

if __name__ == "__main__":
    unittest.main()
