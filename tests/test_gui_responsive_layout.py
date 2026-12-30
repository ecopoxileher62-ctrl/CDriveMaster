import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdrivemaster.gui import CDriveMasterApp


class ResponsiveLayoutTests(unittest.TestCase):
    def _build(self, scaling: float):
        import tkinter as tk

        root = tk.Tk()
        root.tk.call("tk", "scaling", scaling)
        app = CDriveMasterApp(root)
        root.update_idletasks()
        root.update()
        return root, app

    def test_dashboard_content_lives_in_a_scroll_container(self):
        root, app = self._build(96 / 72.0)
        try:
            self.assertTrue(hasattr(app, "scroll_canvas"))
            self.assertTrue(hasattr(app, "content_frame"))
            scrollregion = app.scroll_canvas.cget("scrollregion")
            self.assertTrue(scrollregion)
            content_height = float(scrollregion.split()[3])
            self.assertGreaterEqual(content_height, app.content_frame.winfo_reqheight() - 2)
        finally:
            app.shutdown()
            root.destroy()

    def test_window_grows_with_the_content_instead_of_clipping_it(self):
        root, app = self._build(96 / 72.0)
        try:
            width, height = (int(value) for value in root.geometry().split("+")[0].split("x"))
            self.assertGreaterEqual(width, 1120)
            self.assertGreater(height, 760)
            screen_height = root.winfo_screenheight()
            self.assertLessEqual(height, screen_height)
        finally:
            app.shutdown()
            root.destroy()

    def test_content_stays_reachable_at_high_scaling(self):
        root, app = self._build((96 / 72.0) * 2.0)
        try:
            requested = app.content_frame.winfo_reqheight()
            scrollregion = app.scroll_canvas.cget("scrollregion")
            scroll_height = float(scrollregion.split()[3])
            width, height = (int(value) for value in root.geometry().split("+")[0].split("x"))
            self.assertGreaterEqual(scroll_height, requested - 2)
            self.assertTrue(height >= requested or height >= root.winfo_screenheight() - 140)
        finally:
            app.shutdown()
            root.destroy()

    def test_shutdown_cancels_pending_timers(self):
        root, app = self._build(96 / 72.0)
        try:
            self.assertFalse(app._closed)
            app.shutdown()
            self.assertTrue(app._closed)
            self.assertIsNone(app._poll_after_id)
            self.assertEqual(app._after_ids, [])
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
