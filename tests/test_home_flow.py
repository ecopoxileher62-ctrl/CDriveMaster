import sys
from unittest.mock import patch

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Tk desktop")
def test_home_shortcuts_and_scan():
    import tkinter as tk
    from tkinter import ttk
    from cdrivemaster.gui import CDriveMasterApp
    from cdrivemaster.cleaner_center import CacheCleanupCenter

    root = tk.Tk()
    root.withdraw()
    try:
        app = CDriveMasterApp(root)
        buttons = {b.cget("text"): b for row in app.content_frame.winfo_children()
                   for b in row.winfo_children() if isinstance(b, ttk.Button)}
        toggle = buttons["展开统计与计划"]
        toggle.invoke()
        assert toggle.cget("text") == "收起统计与计划"
        toggle.invoke()
        assert toggle.cget("text") == "展开统计与计划"
        for name, tab in [("大文件", "大文件"), ("重复文件", "重复文件"),
                          ("数据迁移", "数据迁移"), ("隔离恢复", "隔离与恢复"),
                          ("系统瘦身", "系统空间治理"), ("微信 QQ", "微信 QQ")]:
            buttons[name].invoke()
            area = root.nametowidget(app.notebook.select())
            group = next(x for x in area.winfo_children() if isinstance(x, ttk.Notebook))
            assert group.tab(group.select(), "text") == tab
        with patch.object(CacheCleanupCenter, "scan") as scan:
            buttons["扫描缓存"].invoke()
            buttons["扫描缓存"].invoke()
            scan.assert_called_once()
            center = app._cache_center
            assert center.execute_button.instate(["disabled"])
            with patch("cdrivemaster.cleaner_center.filedialog.askdirectory", return_value="") as choose:
                center.tree.insert("", "end", iid="0")
                center.tree.selection_set("0")
                center.make_plan()
                choose.assert_called_once()
                assert not center.busy and center.plan is None
    finally:
        root.destroy()
