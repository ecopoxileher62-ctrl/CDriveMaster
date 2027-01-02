from __future__ import annotations

import json
import queue
import threading
from pathlib import Path
from typing import Any

from .scanner import DriveScanner, save_report
from .cleaning.preview import preview_cleanup_candidates
from .analysis.hibernation import build_hibernation_plan
from .analysis.system_actions import build_component_cleanup_plan
from .analysis.component_store import analyze_component_store
from .analysis.system_storage import build_system_storage_report
from .analysis.system_governance import build_system_governance_advice
from .analysis.system_restore import build_restore_point_plan, create_restore_point, CONFIRM_TOKEN as RESTORE_POINT_CONFIRM_TOKEN
from .analysis.restore_points import list_restore_points
from .analysis.vss_storage import inspect_vss_storage
from .analysis.crash_dumps import build_crash_dump_report
from .analysis.wer_quarantine import preview_old_wer_reports
from .analysis.opportunities import build_opportunity_report
from .analysis.update_cache import build_update_cache_report
from .analysis.space_tracking import capture_space_snapshot, save_space_snapshot, compare_history
from .analysis.application_cache import build_application_cache_report
from .analysis.developer_cache import build_developer_cache_report
from .analysis.duplicates import find_exact_duplicates
from .analysis.duplicate_review import build_duplicate_keeper_review
from .analysis.software_residue import build_software_residue_report
from .migration.staging import build_migration_plan, execute_staging_copy, verify_staged_copy_for_release
from .migration.single_file import build_single_file_migration_plan, execute_single_file_staging_copy
from .migration.release_gate import build_source_release_review
from .migration.application_adapters import run_chromium_isolated_cache_smoke
from .analysis.cache_cleaner import preview_discovered_cache, clean_discovered_cache, CONFIRM_TOKEN
from .migration.profiles import discover_migration_profiles
from .migration.profile_cache import list_migratable_cache_profiles, build_profile_cache_migration_review
from .migration.cache_recovery import build_cache_interruption_recovery_plan, execute_cache_interruption_recovery
from .analysis.temp_cleaner import discover_temp_roots, preview_stale_temp_files, clean_stale_temp_files, CONFIRM_TOKEN as TEMP_CLEAN_CONFIRM_TOKEN
from .analysis.temp_quarantine import restore_stale_temp_quarantine
from .analysis.quarantine_expiry import build_quarantine_expiry_plan, permanently_delete_expired_quarantine
from .analysis.space_measurement import capture_volume_snapshot, compare_volume_snapshots
from .analysis.dashboard import build_dashboard_summary
from .analysis.action_queue import build_action_queue
from .analysis.large_file_review import build_large_file_review
from .analysis.package_inventory import build_package_inventory
from .analysis.cache_opportunities import build_cache_opportunity_report
from .analysis.one_click_plan import build_one_click_slimming_plan
from .analysis.cleanup_task_center import build_cleanup_task_center
from .analysis.cleanup_run_report import build_cleanup_run_report
from .analysis.cleanup_history import build_history_view, filter_history_events
from .analysis.unified_review import build_unified_review_report
from .analysis.inventory import analyze_directories
from .analysis.tencent_data import build_tencent_data_inventory
from .analysis.space_ledger import summarize_space_ledger
from .system_change_journal import list_system_change_records
from .recovery_center import build_recovery_assessment
from .system_governance_dashboard import build_system_governance_dashboard


def format_bytes(value: int | float | None) -> str:
    if value is None:
        return "未知"
    amount = float(value)
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if abs(amount) < 1024 or unit == units[-1]:
            return f"{amount:,.1f} {unit}" if unit != "B" else f"{int(amount):,} B"
        amount /= 1024
    return f"{amount:,.1f} TB"


def summarize_scan(report: dict[str, Any]) -> dict[str, str]:
    volume = report.get("volume", {})
    totals = report.get("totals", {})
    total = volume.get("total_bytes")
    free = volume.get("free_bytes")
    used = max(0, int(total) - int(free)) if total is not None and free is not None else None
    return {
        "total": format_bytes(total),
        "used": format_bytes(used),
        "free": format_bytes(free),
        "files": f"{int(totals.get('file_count', 0)):,}",
        "directories": f"{int(totals.get('directory_count', 0)):,}",
        "errors": f"{int(totals.get('error_count', 0)):,}",
    }


def build_readonly_analysis(root: str = "C:/", scanner_factory=DriveScanner, progress_callback=None) -> dict:
    """Run the current read-only scan and candidate analysis pipeline."""
    scanner = scanner_factory(root)
    scan = scanner.scan(progress_callback=progress_callback) if scanner_factory is DriveScanner else scanner.scan()
    warnings = []
    def optional(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, OverflowError, ValueError, RuntimeError) as exc:
            warnings.append(f"{getattr(fn, '__name__', '专项')} ({type(exc).__name__}, {getattr(exc, 'errno', None)})")
            return {"status": "UNKNOWN", "execution_performed": False, "errors": 1}

    directory_inventory = optional(analyze_directories)
    tencent_data_inventory = optional(build_tencent_data_inventory, )
    cleanup = optional(preview_cleanup_candidates, )
    hibernation = optional(build_hibernation_plan, root)
    winsxs = optional(build_component_cleanup_plan, root)
    component_store_analysis = optional(analyze_component_store, )
    system_storage = optional(build_system_storage_report, )
    crash_dumps = optional(build_crash_dump_report, )
    local_appdata = Path.home() / "AppData/Local"
    stale_temp_previews = []
    for temp_root in discover_temp_roots():
        try:
            stale_temp_previews.append(preview_stale_temp_files(temp_root))
        except (OSError, RuntimeError, ValueError) as exc:
            stale_temp_previews.append({
                "label": temp_root.get("label", "临时文件"),
                "path": temp_root.get("path"),
                "status": "BLOCKED",
                "error": repr(exc),
                "execution_performed": False,
            })
    wer_quarantine = optional(preview_old_wer_reports, 
        Path("C:/Windows"),
        local_appdata / "CDriveMaster/Quarantine/WindowsErrorReports",
    ) if Path("C:/Windows").exists() else {
        "schema": "cdrivemaster.wer-quarantine-preview.v1",
        "candidate_count": 0, "candidate_logical_bytes": 0,
        "candidates": [], "errors": 0, "truncated": False,
        "read_only": True, "execution_performed": False,
        "notice": "当前未发现 C:/Windows，跳过 WER 隔离预览。",
    }
    update_cache = optional(build_update_cache_report, )
    application_cache = optional(build_application_cache_report, cleanup)
    developer_cache = optional(build_developer_cache_report, discover_defaults=True)
    opportunities = optional(build_opportunity_report, 
        cleanup_preview=cleanup,
        hibernation_plan=hibernation,
        winsxs_plan=winsxs,
        scan_report=scan,
        limit=20,
    )
    action_queue = optional(build_action_queue, opportunities, limit=20)
    large_file_review = optional(build_large_file_review, scan, limit=100)
    package_inventory = optional(build_package_inventory, )
    cache_opportunities = optional(build_cache_opportunity_report, application_cache, developer_cache)
    unified_review = optional(build_unified_review_report, cleanup, large_file_review, action_queue, limit=50)
    return {
        "product": "C Drive Master",
        "stage": "G4.45-reversible-temp-quarantine",
        "read_only": True,
        "scan": scan,
        "analysis_warnings": warnings,
        "directory_inventory": directory_inventory,
        "tencent_data_inventory": tencent_data_inventory,
        "cleanup_preview": cleanup,
        "hibernation_plan": hibernation,
        "winsxs_plan": winsxs,
        "component_store_analysis": component_store_analysis,
        "system_storage": system_storage,
        "crash_dumps": crash_dumps,
        "wer_quarantine_preview": wer_quarantine,
        "stale_temp_previews": stale_temp_previews,
        "update_cache": update_cache,
        "application_cache": application_cache,
        "developer_cache": developer_cache,
        "opportunities": opportunities,
        "action_queue": action_queue,
        "large_file_review": large_file_review,
        "cache_opportunities": cache_opportunities,
        "unified_review": unified_review,
        "cleanup_history": optional(read_cleanup_history_dashboard, ),
        "execution_performed": False,
        "notice": "本轮只分析和排序，不执行删除、压缩、迁移或系统设置修改。",
    }



def build_directory_inventory_view(
    rows: list[dict] | None,
    *,
    query: str = "",
    sort_by: str = "占用",
    descending: bool = True,
    limit: int = 200,
) -> list[dict]:
    """Filter and sort directory metadata rows; never sums nested directory sizes."""
    selected = []
    needle = str(query or "").strip().casefold()
    for row in rows or []:
        category = str(row.get("category", ""))
        path = str(row.get("path", ""))
        risk = str(row.get("risk", "未知"))
        if needle and needle not in f"{category} {path} {risk}".casefold():
            continue
        selected.append(row)

    key_map = {
        "占用": lambda row: int(row.get("bytes", 0) or 0),
        "文件数": lambda row: int(row.get("files", 0) or 0),
        "子目录数": lambda row: int(row.get("directories", 0) or 0),
        "路径": lambda row: str(row.get("path", "")).casefold(),
        "风险": lambda row: str(row.get("risk", "未知")).casefold(),
    }
    key = key_map.get(sort_by, key_map["占用"])
    selected.sort(key=key, reverse=bool(descending))
    return selected[:max(1, min(int(limit), 1000))]

class CDriveMasterApp:
    """Tk desktop shell. All filesystem analysis runs off the UI thread."""

    def __init__(self, root=None):
        import tkinter as tk
        from tkinter import ttk, messagebox, filedialog

        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.filedialog = filedialog
        self.root = root or tk.Tk()
        self.root.title("C Drive Master")
        self.root.geometry("1120x760")
        self.root.minsize(900, 650)
        self.events: queue.Queue = queue.Queue()
        self.last_report: dict | None = None
        self.scanning = False
        self.opportunity_rows: list[dict] = []
        self._closed = False
        self._after_ids: list[str] = []
        self._poll_after_id = None
        self.recovery_loading = False

        self.root.configure(bg="#f3f5f8")
        style = ttk.Style(self.root)
        try:
            style.theme_use("vista" if "vista" in style.theme_names() else "clam")
        except Exception:
            pass
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 22, "bold"))
        style.configure("Sub.TLabel", font=("Microsoft YaHei UI", 10))
        style.configure("Metric.TLabel", font=("Microsoft YaHei UI", 17, "bold"))
        style.configure("Card.TLabelframe", padding=12)
        style.configure("Card.TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"))
        style.configure("Action.TButton", padding=(14, 9), font=("Microsoft YaHei UI", 10))
        style.configure("Treeview", rowheight=27, font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))

        # The dashboard is far taller than the default window, and high-DPI
        # scaling makes it taller still.  A fixed window silently cut the
        # bottom of the interface, so the content lives in a scrollable
        # canvas and the window size adapts to the real content.
        self.scroll_container = ttk.Frame(self.root)
        self.scroll_container.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(
            self.scroll_container, highlightthickness=0, bd=0, bg="#f3f5f8"
        )
        self.vertical_scroll = ttk.Scrollbar(
            self.scroll_container, orient="vertical", command=self.scroll_canvas.yview
        )
        self.horizontal_scroll = ttk.Scrollbar(
            self.scroll_container, orient="horizontal", command=self.scroll_canvas.xview
        )
        self.scroll_canvas.configure(
            yscrollcommand=self.vertical_scroll.set, xscrollcommand=self.horizontal_scroll.set
        )
        self.scroll_canvas.grid(row=0, column=0, sticky="nsew")
        self.vertical_scroll.grid(row=0, column=1, sticky="ns")
        self.horizontal_scroll.grid(row=1, column=0, sticky="ew")
        self.scroll_container.rowconfigure(0, weight=1)
        self.scroll_container.columnconfigure(0, weight=1)
        outer = ttk.Frame(self.scroll_canvas, padding=20)
        self.content_frame = outer
        self._content_window = self.scroll_canvas.create_window((0, 0), window=outer, anchor="nw")
        outer.bind("<Configure>", self._sync_scroll_region)
        self.scroll_canvas.bind("<Configure>", self._sync_content_width)
        self.scroll_canvas.bind_all("<MouseWheel>", self._scroll_with_wheel, add="+")
        header = ttk.Frame(outer)
        header.pack(fill="x")
        ttk.Label(header, text="C Drive Master", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="清理日常缓存，直接点「扫描缓存」。想知道空间花在哪儿，点「一键全面分析」。",
                  style="Sub.TLabel").pack(anchor="w", pady=(3, 9))
        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="扫描缓存", style="Action.TButton",
                   command=self.open_cleaner_center).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="设计软件", command=lambda: self.open_cleaner_center(True)).pack(side="left", padx=(0, 8))
        self.scan_button = ttk.Button(actions, text="一键全面分析", style="Action.TButton",
                                      command=self.start_scan)
        self.scan_button.pack(side="left")
        more = tk.Menu(actions, tearoff=False)
        for label, command in (("打开分析报告", self.open_report), ("导出分析报告", self.save_report_copy),
                               ("记录空间基线", self.capture_baseline), ("对比空间变化", self.compare_baseline)):
            more.add_command(label=label, command=command)
        ttk.Menubutton(actions, text="报告与对比", menu=more).pack(side="right")
        shortcuts = ttk.Frame(outer)
        shortcuts.pack(fill="x", pady=(0, 7))

        self.history_path = Path.home() / ".cdrivemaster" / "space-history.json"
        self.status = tk.StringVar(
            value="扫描只读取本机数据。清理、迁移和系统设置变更需另行确认。"
        )
        ttk.Label(outer, textvariable=self.status, wraplength=1050).pack(anchor="w", pady=(0, 4))
        self.scan_progress_text = tk.StringVar(value="扫描尚未开始")
        ttk.Label(outer, textvariable=self.scan_progress_text, wraplength=1050, style="Sub.TLabel").pack(
            anchor="w", pady=(0, 3)
        )
        self.scan_progress = ttk.Progressbar(outer, mode="indeterminate", length=420)
        self.scan_progress.pack(fill="x", pady=(0, 9))

        details = ttk.Frame(outer)
        def toggle_details():
            if details.winfo_manager():
                details.pack_forget()
                toggle.configure(text="展开统计与计划")
            else:
                details.pack(fill="x", before=self.notebook)
                toggle.configure(text="收起统计与计划")
        toggle = ttk.Button(actions, text="展开统计与计划", command=toggle_details)
        toggle.pack(side="right", padx=6)

        metrics = ttk.Frame(details)
        metrics.pack(fill="x")
        self.metric_vars = {}
        for key, title in [
            ("total", "C盘总容量"), ("used", "已使用"), ("free", "可用空间"),
            ("files", "文件数量"), ("directories", "目录数量"), ("errors", "扫描异常")
        ]:
            card = ttk.LabelFrame(metrics, text=title, style="Card.TLabelframe")
            card.pack(side="left", fill="both", expand=True, padx=(0, 7), pady=(0, 10))
            var = tk.StringVar(value="—")
            self.metric_vars[key] = var
            ttk.Label(card, textvariable=var, style="Metric.TLabel").pack(anchor="w")

        summary_frame = ttk.LabelFrame(details, text="瘦身收益总览（只读评估，不代表保证释放）", style="Card.TLabelframe")
        summary_frame.pack(fill="x", pady=(0, 10))
        self.dashboard_vars = {}
        for key, label in [
            ("cache_count", "缓存候选文件"),
            ("candidate_size", "候选逻辑大小"),
            ("opportunity_count", "待评估建议"),
            ("verified_reclaim", "C盘历史实测净变化"),
        ]:
            cell = ttk.Frame(summary_frame)
            cell.pack(side="left", fill="x", expand=True, padx=8, pady=5)
            ttk.Label(cell, text=label, style="Sub.TLabel").pack(anchor="w")
            value = tk.StringVar(value="—")
            self.dashboard_vars[key] = value
            ttk.Label(cell, textvariable=value, style="Metric.TLabel").pack(anchor="w")
        self.dashboard_notice = tk.StringVar(
            value="完成全面分析后，这里会区分缓存候选、分析建议和已验证的真实释放量。"
        )
        ttk.Label(summary_frame, textvariable=self.dashboard_notice, wraplength=1040).pack(
            anchor="w", padx=8, pady=(0, 6)
        )
        self.action_plan_notice = tk.StringVar(
            value="一键瘦身计划：完成全面分析后，按风险和处理类别整理分阶段任务；不会自动删除文件。"
        )
        ttk.Label(summary_frame, textvariable=self.action_plan_notice, wraplength=1040).pack(
            anchor="w", padx=8, pady=(0, 6)
        )
        ttk.Button(
            summary_frame, text="导出一键瘦身计划",
            command=self.save_action_plan_copy
        ).pack(anchor="e", padx=8, pady=(0, 6))
        self.action_plan = None
        self.next_action_var = tk.StringVar(
            value="下一步建议：先运行全面分析；系统会按风险和证据整理人工复核队列。"
        )
        ttk.Label(
            details, textvariable=self.next_action_var, wraplength=1040,
            style="Sub.TLabel"
        ).pack(anchor="w", pady=(0, 8))

        # Four task-oriented work areas replace the previous flat wall of tabs.
        notebook = ttk.Notebook(outer)
        self.notebook = notebook
        notebook.pack(fill="both", expand=True)
        health_area = ttk.Frame(notebook, padding=6)
        slimming_area = ttk.Frame(notebook, padding=6)
        system_area = ttk.Frame(notebook, padding=6)
        recovery_area = ttk.Frame(notebook, padding=6)
        notebook.add(health_area, text="① 体检")
        notebook.add(slimming_area, text="② 瘦身")
        notebook.add(system_area, text="③ 系统治理")
        notebook.add(recovery_area, text="④ 恢复与迁移")

        health_notebook = ttk.Notebook(health_area)
        health_notebook.pack(fill="both", expand=True)
        slimming_notebook = ttk.Notebook(slimming_area)
        slimming_notebook.pack(fill="both", expand=True)
        system_notebook = ttk.Notebook(system_area)
        system_notebook.pack(fill="both", expand=True)
        recovery_notebook = ttk.Notebook(recovery_area)
        recovery_notebook.pack(fill="both", expand=True)

        category_tab = ttk.Frame(health_notebook, padding=10)
        directory_tab = ttk.Frame(health_notebook, padding=10)
        tencent_tab = ttk.Frame(health_notebook, padding=10)
        detail_tab = ttk.Frame(health_notebook, padding=10)
        health_notebook.add(category_tab, text="空间占用")
        health_notebook.add(directory_tab, text="目录地图")
        health_notebook.add(tencent_tab, text="微信 QQ")
        health_notebook.add(detail_tab, text="扫描详情")

        task_center_tab = ttk.Frame(slimming_notebook, padding=10)
        opportunity_tab = ttk.Frame(slimming_notebook, padding=10)
        app_cache_tab = ttk.Frame(slimming_notebook, padding=10)
        dev_cache_tab = ttk.Frame(slimming_notebook, padding=10)
        duplicate_tab = ttk.Frame(slimming_notebook, padding=10)
        large_file_tab = ttk.Frame(slimming_notebook, padding=10)
        slimming_notebook.add(task_center_tab, text="清理任务")
        slimming_notebook.add(opportunity_tab, text="优先建议")
        slimming_notebook.add(app_cache_tab, text="应用缓存")

        ttk.Label(
            task_center_tab,
            text="统一整理扫描发现的清理候选。重叠范围会被阻断；此列表用于复核和排序，不会直接删除文件。",
            wraplength=1000, justify="left"
        ).pack(fill="x", pady=(0, 8))
        task_center_actions = ttk.Frame(task_center_tab)
        task_center_actions.pack(fill="x", pady=(0, 8))
        self.cleanup_task_summary = tk.StringVar(value="请先运行全面体检。")
        ttk.Label(task_center_actions, textvariable=self.cleanup_task_summary).pack(side="left", fill="x", expand=True)
        ttk.Button(
            task_center_actions, text="导出任务清单",
            command=self.save_cleanup_task_center_copy
        ).pack(side="right")
        task_center_body = ttk.Frame(task_center_tab)
        task_center_body.pack(fill="both", expand=True)
        self.cleanup_task_tree = ttk.Treeview(
            task_center_body,
            columns=("category", "risk", "status", "candidate"),
            show="tree headings", height=11
        )
        self.cleanup_task_tree.heading("#0", text="清理项目")
        self.cleanup_task_tree.column("#0", width=260, anchor="w")
        for column, heading, width in [
            ("category", "类型", 150), ("risk", "风险", 90),
            ("status", "状态", 180), ("candidate", "候选上限（非承诺）", 170)
        ]:
            self.cleanup_task_tree.heading(column, text=heading)
            self.cleanup_task_tree.column(column, width=width, anchor="w")
        task_scroll = ttk.Scrollbar(task_center_body, orient="vertical", command=self.cleanup_task_tree.yview)
        self.cleanup_task_tree.configure(yscrollcommand=task_scroll.set)
        self.cleanup_task_tree.pack(side="left", fill="both", expand=True)
        task_scroll.pack(side="right", fill="y")
        self.cleanup_task_tree.bind("<<TreeviewSelect>>", self.show_cleanup_task_detail)
        self.cleanup_task_detail = tk.Text(task_center_tab, height=8, wrap="word")
        self.cleanup_task_detail.pack(fill="both", expand=True, pady=(8, 0))
        self._cleanup_task_rows = {}
        slimming_notebook.add(dev_cache_tab, text="开发缓存")
        slimming_notebook.add(duplicate_tab, text="重复文件")
        slimming_notebook.add(large_file_tab, text="大文件")

        cleanup_history_tab = ttk.Frame(slimming_notebook, padding=10)
        slimming_notebook.add(cleanup_history_tab, text="清理历史")
        ttk.Label(
            cleanup_history_tab,
            text="查看真实清理事务、逻辑删除量与卷级实测净变化。筛选只影响当前显示，不会修改历史账本。",
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        cleanup_history_filters = ttk.Frame(cleanup_history_tab)
        cleanup_history_filters.pack(fill="x", pady=(0, 8))
        self.cleanup_history_query = tk.StringVar()
        self.cleanup_history_status = tk.StringVar(value="全部")
        self.cleanup_history_from = tk.StringVar()
        self.cleanup_history_to = tk.StringVar()
        ttk.Label(cleanup_history_filters, text="关键词").pack(side="left")
        ttk.Entry(cleanup_history_filters, textvariable=self.cleanup_history_query, width=18).pack(side="left", padx=(4, 8))
        ttk.Label(cleanup_history_filters, text="结果").pack(side="left")
        ttk.Combobox(
            cleanup_history_filters, textvariable=self.cleanup_history_status,
            values=("全部", "成功", "失败", "未测量"), state="readonly", width=9
        ).pack(side="left", padx=(4, 8))
        ttk.Label(cleanup_history_filters, text="从").pack(side="left")
        ttk.Entry(cleanup_history_filters, textvariable=self.cleanup_history_from, width=11).pack(side="left", padx=4)
        ttk.Label(cleanup_history_filters, text="至").pack(side="left")
        ttk.Entry(cleanup_history_filters, textvariable=self.cleanup_history_to, width=11).pack(side="left", padx=4)
        ttk.Button(
            cleanup_history_filters, text="筛选 / 刷新",
            command=self.refresh_cleanup_history
        ).pack(side="left", padx=6)
        ttk.Button(
            cleanup_history_filters, text="导出当前结果",
            command=self.export_cleanup_history
        ).pack(side="left", padx=6)
        self.cleanup_history_summary = tk.StringVar(value="尚未读取清理历史。")
        ttk.Label(
            cleanup_history_tab, textvariable=self.cleanup_history_summary,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        cleanup_history_body = ttk.Frame(cleanup_history_tab)
        cleanup_history_body.pack(fill="both", expand=True)
        self.cleanup_history_tree = ttk.Treeview(
            cleanup_history_body,
            columns=("time", "action", "status", "logical", "measured"),
            show="headings", height=10
        )
        for column, heading, width in [
            ("time", "时间", 165), ("action", "清理类型", 190),
            ("status", "结果", 100), ("logical", "逻辑删除量", 120),
            ("measured", "实测净变化", 120)
        ]:
            self.cleanup_history_tree.heading(column, text=heading)
            self.cleanup_history_tree.column(column, width=width, anchor="w")
        cleanup_history_scroll = ttk.Scrollbar(
            cleanup_history_body, orient="vertical", command=self.cleanup_history_tree.yview
        )
        self.cleanup_history_tree.configure(yscrollcommand=cleanup_history_scroll.set)
        self.cleanup_history_tree.pack(side="left", fill="both", expand=True)
        cleanup_history_scroll.pack(side="right", fill="y")
        self.cleanup_history_tree.bind("<<TreeviewSelect>>", self.show_cleanup_history_detail)
        self.cleanup_history_detail = tk.Text(cleanup_history_tab, height=8, wrap="word")
        self.cleanup_history_detail.pack(fill="both", expand=True, pady=(8, 0))
        self._cleanup_history_rows = {}
        self._cleanup_history_all_rows = []

        system_governance_tab = ttk.Frame(system_notebook, padding=10)
        system_notebook.add(system_governance_tab, text="系统空间治理")

        migration_tab = ttk.Frame(recovery_notebook, padding=10)
        quarantine_tab = ttk.Frame(recovery_notebook, padding=10)
        recovery_notebook.add(migration_tab, text="数据迁移")
        recovery_notebook.add(quarantine_tab, text="隔离与恢复")
        system_history_tab = ttk.Frame(recovery_notebook, padding=10)
        recovery_notebook.add(system_history_tab, text="系统操作记录")
        def jump(area, group, page):
            notebook.select(area)
            group.select(page)
            self.scroll_canvas.yview_moveto(0)
        for title, area, group, page in (
            ("微信 QQ", health_area, health_notebook, tencent_tab),
            ("大文件", slimming_area, slimming_notebook, large_file_tab),
            ("重复文件", slimming_area, slimming_notebook, duplicate_tab),
            ("数据迁移", recovery_area, recovery_notebook, migration_tab),
            ("系统瘦身", system_area, system_notebook, system_governance_tab),
            ("隔离恢复", recovery_area, recovery_notebook, quarantine_tab),
        ):
            ttk.Button(shortcuts, text=title, command=lambda a=area, g=group, p=page: jump(a, g, p)
                       ).pack(side="left", padx=(0, 5))
        ttk.Label(
            system_history_tab,
            text="查看休眠、虚拟内存、系统还原等系统级操作的前后记录。此页面只读，不会自动回滚或修改 Windows 设置。",
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        history_actions = ttk.Frame(system_history_tab)
        history_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(history_actions, text="刷新操作记录", command=self.refresh_system_change_history).pack(side="left")
        self.system_history_summary = tk.StringVar(value="尚未加载系统操作记录。")
        ttk.Label(system_history_tab, textvariable=self.system_history_summary, wraplength=1030).pack(fill="x", pady=(0, 6))
        history_body = ttk.Frame(system_history_tab)
        history_body.pack(fill="both", expand=True)
        self.system_history_tree = ttk.Treeview(
            history_body, columns=("time", "operation", "status", "integrity"),
            show="headings", height=9
        )
        for column, heading, width in [
            ("time", "时间", 175), ("operation", "操作", 180),
            ("status", "结果", 120), ("integrity", "完整性", 130)
        ]:
            self.system_history_tree.heading(column, text=heading)
            self.system_history_tree.column(column, width=width, anchor="w")
        history_scroll = ttk.Scrollbar(history_body, orient="vertical", command=self.system_history_tree.yview)
        self.system_history_tree.configure(yscrollcommand=history_scroll.set)
        self.system_history_tree.pack(side="left", fill="both", expand=True)
        history_scroll.pack(side="right", fill="y")
        self.system_history_tree.bind("<<TreeviewSelect>>", self.show_system_change_history_detail)
        self.system_history_detail = tk.Text(system_history_tab, height=10, wrap="word")
        self.system_history_detail.pack(fill="both", expand=True, pady=(8, 0))
        self._system_history_records = {}

        self.quarantine_manifest_var = tk.StringVar(value="尚未选择隔离批次清单")
        self.quarantine_plan_var = tk.StringVar(
            value="选择隔离批次 manifest.json 后，可查看保留期、到期资格和文件完整性。"
        )
        ttk.Label(
            quarantine_tab,
            text="隔离批次管理：默认保留 30 天；未到期、哈希异常、旧版无哈希清单或路径异常的文件不会进入自动清理候选。",
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        ttk.Label(
            quarantine_tab, textvariable=self.quarantine_manifest_var,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        quarantine_actions = ttk.Frame(quarantine_tab)
        quarantine_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(
            quarantine_actions, text="选择隔离批次清单",
            command=self.select_quarantine_manifest
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            quarantine_actions, text="检查到期资格",
            command=self.preview_quarantine_expiry
        ).pack(side="left", padx=6)
        ttk.Button(
            quarantine_actions, text="恢复本批次文件",
            command=self.restore_quarantine_batch
        ).pack(side="left", padx=6)
        ttk.Button(
            quarantine_actions, text="永久清理已到期文件",
            command=self.delete_expired_quarantine_batch
        ).pack(side="left", padx=6)
        ttk.Label(
            quarantine_tab, textvariable=self.quarantine_plan_var,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        self.quarantine_details = tk.Text(
            quarantine_tab, wrap="word", height=17, relief="flat", padx=8, pady=8
        )
        self.quarantine_details.pack(fill="both", expand=True)
        self.quarantine_details.insert(
            "1.0",
            "使用步骤：\n"
            "1. 选择隔离批次目录中的 manifest.json。\n"
            "2. 点击“检查到期资格”，只读核验保留期、文件路径、大小和 SHA-256。\n"
            "3. 需要恢复时，点击“恢复本批次文件”；原位置已有同名文件时不会覆盖。\n"
            "4. 只有到期且校验通过的文件才可进入永久清理；执行前必须输入本批次专属确认短语。\n\n"
            "注意：隔离期间文件仍占用原磁盘空间；逻辑删除量不等于 C 盘实际释放量。"
        )
        self.quarantine_details.configure(state="disabled")
        self.quarantine_manifest_path = None
        self.quarantine_expiry_plan = None

        self.large_file_summary = tk.StringVar(
            value="列出扫描器发现的最大文件，并按用途初筛；不代表无用文件，不自动删除或迁移。"
        )
        ttk.Label(
            large_file_tab, textvariable=self.large_file_summary, wraplength=1030
        ).pack(fill="x", pady=(0, 8))
        self.large_file_tree = ttk.Treeview(
            large_file_tab,
            columns=("name", "size", "group", "risk", "age", "path"),
            show="headings", height=15
        )
        for col, title, width, anchor in [
            ("name", "文件名称", 190, "w"),
            ("size", "逻辑大小", 110, "e"),
            ("group", "用途初筛", 170, "center"),
            ("risk", "风险", 75, "center"),
            ("age", "修改距今", 90, "center"),
            ("path", "完整路径", 480, "w"),
        ]:
            self.large_file_tree.heading(col, text=title)
            self.large_file_tree.column(col, width=width, anchor=anchor)
        self.large_file_tree.pack(fill="both", expand=True)
        ttk.Button(
            large_file_tab, text="将选中文件复制到其他磁盘并校验（保留原件）",
            command=self.start_single_file_migration
        ).pack(anchor="w", pady=(8, 0))
        self.large_file_detail = tk.StringVar(value="选择文件查看处理建议。")
        ttk.Label(
            large_file_tab, textvariable=self.large_file_detail,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(8, 0))
        self.large_file_tree.bind("<<TreeviewSelect>>", self._show_large_file_detail)
        self.large_file_rows = []

        self.category_chart = tk.Canvas(
            category_tab, height=250, background="#ffffff",
            highlightthickness=1, highlightbackground="#d8dee8"
        )
        self.category_chart.pack(fill="x", expand=False, pady=(0, 8))
        self.category_chart.bind("<Configure>", self._draw_category_chart)
        self.category_chart_rows = []
        self.category_tree = ttk.Treeview(
            category_tab, columns=("category", "size", "files"), show="headings", height=10
        )
        for col, title, width, anchor in [
            ("category", "空间分类", 500, "w"),
            ("size", "逻辑占用", 180, "e"),
            ("files", "文件数量", 130, "e"),
        ]:
            self.category_tree.heading(col, text=title)
            self.category_tree.column(col, width=width, anchor=anchor)
        self.category_tree.pack(fill="both", expand=True)

        self.directory_inventory_notice = tk.StringVar(
            value="目录空间地图会列出常见高占用位置。嵌套目录统计可能重叠，不可直接求和；只读，不代表可清理。"
        )
        ttk.Label(
            directory_tab, textvariable=self.directory_inventory_notice,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 6))
        directory_controls = ttk.Frame(directory_tab)
        directory_controls.pack(fill="x", pady=(0, 6))
        self.directory_query_var = tk.StringVar(value="")
        self.directory_sort_var = tk.StringVar(value="占用")
        self.directory_descending_var = tk.BooleanVar(value=True)
        ttk.Label(directory_controls, text="搜索目录/类别").pack(side="left")
        directory_search = ttk.Entry(
            directory_controls, textvariable=self.directory_query_var, width=30
        )
        directory_search.pack(side="left", padx=(5, 12))
        ttk.Label(directory_controls, text="排序").pack(side="left")
        ttk.Combobox(
            directory_controls, textvariable=self.directory_sort_var,
            values=("占用", "文件数", "子目录数", "路径", "风险"),
            state="readonly", width=11
        ).pack(side="left", padx=5)
        ttk.Checkbutton(
            directory_controls, text="降序",
            variable=self.directory_descending_var,
            command=self._apply_directory_inventory_filter
        ).pack(side="left", padx=6)
        ttk.Button(
            directory_controls, text="清空搜索",
            command=lambda: self.directory_query_var.set("")
        ).pack(side="left", padx=6)
        self.directory_canvas = tk.Canvas(
            directory_tab, height=260, background="#ffffff",
            highlightthickness=1, highlightbackground="#d8dee8"
        )
        self.directory_canvas.pack(fill="x", expand=False)
        self.directory_tree = ttk.Treeview(
            directory_tab,
            columns=("category", "size", "files", "dirs", "risk", "path"),
            show="headings", height=10
        )
        for col, title, width, anchor in [
            ("category", "目录类别", 190, "w"),
            ("size", "逻辑占用", 110, "e"),
            ("files", "文件数", 80, "e"),
            ("dirs", "子目录数", 80, "e"),
            ("risk", "风险", 140, "center"),
            ("path", "目录路径", 440, "w"),
        ]:
            self.directory_tree.heading(col, text=title)
            self.directory_tree.column(col, width=width, anchor=anchor)
        self.directory_tree.pack(fill="both", expand=True, pady=(8, 0))
        self.directory_tree.bind("<<TreeviewSelect>>", self._show_directory_detail)
        self.directory_rows = []
        self.directory_visible_rows = []
        self.directory_detail = tk.StringVar(
            value="选择目录查看完整路径和安全提示；目录占用可能与父级/子级重叠。"
        )
        ttk.Label(
            directory_tab, textvariable=self.directory_detail,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(6, 0))
        ttk.Button(
            directory_tab, text="复制所选目录路径",
            command=self._copy_directory_path
        ).pack(anchor="w", pady=(5, 0))
        self.directory_query_var.trace_add(
            "write", lambda *_: self._apply_directory_inventory_filter()
        )
        self.directory_sort_var.trace_add(
            "write", lambda *_: self._apply_directory_inventory_filter()
        )

        self.tencent_summary = tk.StringVar(
            value="扫描微信/QQ 常见数据位置，按账号和数据类型统计占用；只读，不会清理聊天记录或附件。"
        )
        ttk.Label(
            tencent_tab, textvariable=self.tencent_summary, wraplength=1030,
            justify="left"
        ).pack(fill="x", pady=(0, 8))
        self.tencent_tree = ttk.Treeview(
            tencent_tab,
            columns=("app", "account", "category", "size", "files", "risk", "path"),
            show="headings", height=15
        )
        for col, title, width, anchor in [
            ("app", "应用", 70, "center"),
            ("account", "账号目录", 145, "w"),
            ("category", "数据类型", 155, "w"),
            ("size", "逻辑占用", 105, "e"),
            ("files", "文件数", 75, "e"),
            ("risk", "风险", 145, "center"),
            ("path", "数据目录", 390, "w"),
        ]:
            self.tencent_tree.heading(col, text=title)
            self.tencent_tree.column(col, width=width, anchor=anchor)
        self.tencent_tree.pack(fill="both", expand=True)
        self.tencent_detail = tk.StringVar(
            value="聊天数据库、图片、视频和附件默认视为个人资料。分类只用于定位，不代表可以删除。"
        )
        ttk.Label(
            tencent_tab, textvariable=self.tencent_detail, wraplength=1030,
            justify="left"
        ).pack(fill="x", pady=(8, 0))
        self.tencent_rows = []

        self.system_governance_summary = tk.StringVar(
            value="检测休眠文件、虚拟内存、系统还原/卷影副本和 Windows 恢复环境。只读诊断，不修改系统设置。"
        )
        ttk.Label(
            system_governance_tab, textvariable=self.system_governance_summary,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(0, 8))
        self.system_governance_tree = ttk.Treeview(
            system_governance_tab,
            columns=("item", "state", "usage", "location", "detail"),
            show="headings", height=10
        )
        for col, title, width, anchor in [
            ("item", "系统项目", 150, "w"),
            ("state", "检测状态", 125, "center"),
            ("usage", "占用/数量", 125, "e"),
            ("location", "位置", 300, "w"),
            ("detail", "说明", 390, "w"),
        ]:
            self.system_governance_tree.heading(col, text=title)
            self.system_governance_tree.column(col, width=width, anchor=anchor)
        self.system_governance_tree.pack(fill="both", expand=True)
        self.system_governance_notice = tk.StringVar(
            value="系统还原点、卷影副本和 WinRE 属于恢复能力。当前页面不提供删除恢复映像或恢复分区的操作。"
        )
        ttk.Label(
            system_governance_tab, textvariable=self.system_governance_notice,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(8, 0))
        recovery_frame = ttk.LabelFrame(
            system_governance_tab, text="恢复能力现状（只读，不会改动系统）",
            style="Card.TLabelframe",
        )
        recovery_frame.pack(fill="x", pady=(10, 0))
        self.recovery_status = tk.StringVar(
            value="尚未读取。点击下方按钮查看系统还原点与卷影副本占用情况。"
        )
        ttk.Label(
            recovery_frame, textvariable=self.recovery_status,
            wraplength=990, justify="left"
        ).pack(fill="x", pady=(4, 6))
        ttk.Button(
            recovery_frame, text="读取恢复能力现状",
            command=self.refresh_recovery_capacity
        ).pack(anchor="w")
        governance_actions = ttk.Frame(system_governance_tab)
        governance_actions.pack(anchor="w", pady=(10, 0))
        ttk.Button(
            governance_actions, text="创建清理前系统还原点",
            command=self.create_prechange_restore_point
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            governance_actions, text="导出系统治理诊断",
            command=self.export_system_governance_report
        ).pack(side="left")

        ttk.Label(
            system_governance_tab, text="系统治理建议（按安全优先级排序）",
            font=("Microsoft YaHei UI", 10, "bold")
        ).pack(anchor="w", pady=(12, 4))
        self.system_governance_advice_tree = ttk.Treeview(
            system_governance_tab,
            columns=("item", "evidence", "estimate", "risk", "advice"),
            show="headings", height=7
        )
        for col, title, width, anchor in [
            ("item", "治理项目", 145, "w"),
            ("evidence", "检测证据", 250, "w"),
            ("estimate", "空间判断", 145, "center"),
            ("risk", "风险", 65, "center"),
            ("advice", "建议", 510, "w"),
        ]:
            self.system_governance_advice_tree.heading(col, text=title)
            self.system_governance_advice_tree.column(col, width=width, anchor=anchor)
        self.system_governance_advice_tree.pack(fill="both", expand=True, pady=(0, 6))
        self.system_governance_advice_notice = tk.StringVar(
            value="系统文件占用不等于安全可释放空间；扫描完成后显示证据和风险。"
        )
        ttk.Label(
            system_governance_tab, textvariable=self.system_governance_advice_notice,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(4, 0))

        opp_frame = ttk.Frame(opportunity_tab)
        opp_frame.pack(fill="both", expand=True)
        self.opportunity_tree = ttk.Treeview(
            opp_frame, columns=("title", "size", "risk", "score"), show="headings", height=15
        )
        for col, title, width, anchor in [
            ("title", "建议处理项目", 390, "w"),
            ("size", "涉及空间/上限", 150, "e"),
            ("risk", "风险", 90, "center"),
            ("score", "优先级分", 100, "e"),
        ]:
            self.opportunity_tree.heading(col, text=title)
            self.opportunity_tree.column(col, width=width, anchor=anchor)
        self.opportunity_tree.pack(fill="both", expand=True)
        self.opportunity_tree.bind("<<TreeviewSelect>>", self._show_opportunity_detail)
        self.opportunity_detail = tk.StringVar(value="选择一项建议，查看证据、处理方式和注意事项。")
        ttk.Label(
            opportunity_tab, textvariable=self.opportunity_detail, wraplength=1030,
            justify="left"
        ).pack(fill="x", pady=(10, 0))

        self.app_cache_tree = ttk.Treeview(
            app_cache_tab,
            columns=("app", "size", "files", "process", "next"),
            show="headings", height=14
        )
        for col, title, width, anchor in [
            ("app", "应用", 130, "w"),
            ("size", "缓存候选逻辑大小", 180, "e"),
            ("files", "文件数", 90, "e"),
            ("process", "进程状态", 130, "center"),
            ("next", "建议", 430, "w"),
        ]:
            self.app_cache_tree.heading(col, text=title)
            self.app_cache_tree.column(col, width=width, anchor=anchor)
        self.app_cache_tree.pack(fill="both", expand=True)
        self.app_cache_detail = tk.StringVar(
            value="此页只统计 Edge、Chrome、Firefox 和 Adobe 的窄范围缓存候选。"
        )
        ttk.Button(
            app_cache_tab, text="扫描疑似卸载残留（只读）",
            command=self.start_software_residue_scan
        ).pack(anchor="w", pady=(8, 0))
        ttk.Label(
            app_cache_tab, textvariable=self.app_cache_detail,
            wraplength=1030, justify="left"
        ).pack(fill="x", pady=(10, 0))
        self.app_cache_tree.bind("<<TreeviewSelect>>", self._show_app_cache_detail)

        self.dev_cache_tree = ttk.Treeview(
            dev_cache_tab, columns=("tool", "path", "size", "status"),
            show="headings", height=13
        )
        for col, title, width, anchor in [
            ("tool", "工具", 110, "w"), ("path", "缓存目录", 560, "w"),
            ("size", "逻辑占用", 150, "e"), ("status", "状态", 150, "center")
        ]:
            self.dev_cache_tree.heading(col, text=title)
            self.dev_cache_tree.column(col, width=width, anchor=anchor)
        self.dev_cache_tree.pack(fill="both", expand=True)
        self.dev_cache_detail = tk.StringVar(
            value="只读查询 pip、npm、pnpm、Yarn 缓存位置及 Docker 磁盘统计；不执行清理。"
        )
        ttk.Label(dev_cache_tab, textvariable=self.dev_cache_detail,
                  wraplength=1030, justify="left").pack(fill="x", pady=(10, 0))
        self.dev_cache_tree.bind("<<TreeviewSelect>>", self._show_dev_cache_detail)

        duplicate_actions = ttk.Frame(duplicate_tab)
        duplicate_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(
            duplicate_actions, text="选择目录并查重",
            style="Action.TButton", command=self.start_duplicate_scan
        ).pack(side="left")
        ttk.Button(
            duplicate_actions, text="为选中组生成保留方案",
            command=self.start_duplicate_keeper_review
        ).pack(side="left", padx=8)
        self.duplicate_summary = tk.StringVar(
            value="只扫描你明确选择的目录；按文件大小预筛，再用 SHA-256 确认完全重复。"
        )
        ttk.Label(duplicate_tab, textvariable=self.duplicate_summary,
                  wraplength=1030).pack(fill="x", pady=(0, 8))
        self.duplicate_tree = ttk.Treeview(
            duplicate_tab, columns=("size", "count", "reclaim", "paths"),
            show="headings", height=13
        )
        for col, title, width, anchor in [
            ("size", "单份大小", 130, "e"), ("count", "副本数", 80, "e"),
            ("reclaim", "理论可回收上限", 160, "e"), ("paths", "文件路径（首个）", 650, "w")
        ]:
            self.duplicate_tree.heading(col, text=title)
            self.duplicate_tree.column(col, width=width, anchor=anchor)
        self.duplicate_tree.pack(fill="both", expand=True)
        self.duplicate_detail = tk.StringVar(value="查重只读，不会删除文件。")
        ttk.Label(duplicate_tab, textvariable=self.duplicate_detail,
                  wraplength=1030, justify="left").pack(fill="x", pady=(8, 0))
        self.duplicate_tree.bind("<<TreeviewSelect>>", self._show_duplicate_detail)

        migration_form = ttk.Frame(migration_tab)
        migration_form.pack(fill="x")
        self.migration_source_var = tk.StringVar()
        self.migration_target_var = tk.StringVar()
        self.selected_migration_profile = None
        ttk.Label(migration_form, text="源数据目录").grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(migration_form, textvariable=self.migration_source_var, width=95).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(migration_form, text="选择源目录", command=self._choose_migration_source).grid(row=0, column=2)
        ttk.Label(migration_form, text="目标磁盘目录").grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(migration_form, textvariable=self.migration_target_var, width=95).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Button(migration_form, text="选择目标目录", command=self._choose_migration_target).grid(row=1, column=2)
        migration_form.columnconfigure(1, weight=1)
        migration_buttons = ttk.Frame(migration_tab)
        migration_buttons.pack(fill="x", pady=12)
        ttk.Button(
            migration_buttons, text="选择已识别应用缓存",
            command=self.choose_known_cache_profile
        ).pack(side="left", padx=(8, 0))
        ttk.Button(migration_buttons, text="生成迁移预检", style="Action.TButton",
                   command=self.start_migration_plan).pack(side="left")
        self.stage_migration_button = ttk.Button(
            migration_buttons, text="复制并校验（不切换）",
            style="Action.TButton", command=self.start_migration_stage, state="disabled"
        )
        self.stage_migration_button.pack(side="left", padx=8)
        self.verify_migration_button = ttk.Button(
            migration_buttons, text="复核副本（不删除源数据）",
            command=self.start_migration_reverification, state="disabled"
        )
        self.verify_migration_button.pack(side="left", padx=8)
        self.release_review_button = ttk.Button(
            migration_buttons, text="生成释放审查报告",
            command=self.start_source_release_review, state="disabled"
        )
        self.release_review_button.pack(side="left", padx=8)
        self.browser_health_button = ttk.Button(
            migration_buttons, text="浏览器隔离启动检查",
            command=self.start_browser_health_check, state="disabled"
        )
        self.browser_health_button.pack(side="left", padx=8)
        self.cache_cleanup_button = ttk.Button(
            migration_buttons, text="检查并清理已识别缓存",
            command=self.start_safe_cache_cleanup
        )
        self.cache_cleanup_button.pack(side="left", padx=8)
        self.developer_cache_button = ttk.Button(
            migration_buttons, text="检查并清理开发工具缓存",
            command=self.start_developer_cache_cleanup
        )
        self.developer_cache_button.pack(side="left", padx=8)
        self.temp_cleanup_button = ttk.Button(
            migration_buttons, text="检查并清理7天前临时文件",
            command=self.start_temp_cleanup
        )
        self.temp_cleanup_button.pack(side="left", padx=8)
        recovery_frame = ttk.LabelFrame(migration_tab, text="清理中断恢复中心", padding=8)
        recovery_frame.pack(fill="x", pady=(4, 8))
        ttk.Button(recovery_frame, text="选择清理事务日志",
                   command=self.choose_cache_recovery_journal).pack(side="left", padx=(0, 8))
        self.cache_recovery_preview_button = ttk.Button(
            recovery_frame, text="检查备份并生成恢复预检",
            command=self.start_cache_recovery_preview, state="disabled")
        self.cache_recovery_preview_button.pack(side="left", padx=8)
        self.cache_recovery_execute_button = ttk.Button(
            recovery_frame, text="恢复缺失文件",
            command=self.start_cache_recovery_execute, state="disabled")
        self.cache_recovery_execute_button.pack(side="left", padx=8)
        self.cache_recovery_journal_var = tk.StringVar(value="尚未选择事务日志")
        ttk.Label(recovery_frame, textvariable=self.cache_recovery_journal_var,
                  wraplength=680).pack(side="left", padx=12, fill="x", expand=True)
        self.cache_recovery_journal = None
        self.cache_recovery_plan = None
        self.migration_summary = tk.StringVar(
            value="选择一个具体的数据/缓存目录和另一块磁盘上的目标目录。当前阶段只预检或复制校验，不会切换路径或删除源数据。"
        )
        ttk.Label(migration_tab, textvariable=self.migration_summary,
                  wraplength=1030, justify="left").pack(fill="x", pady=(4, 6))
        cleanup_report_actions = ttk.Frame(migration_tab)
        cleanup_report_actions.pack(fill="x", pady=(0, 6))
        ttk.Button(
            cleanup_report_actions, text="导出最近一次清理报告",
            command=self.export_latest_cleanup_run_report
        ).pack(side="left")
        self.migration_details = tk.Text(migration_tab, wrap="word", height=13, relief="flat", padx=8, pady=8)
        self.migration_details.pack(fill="both", expand=True)
        self.migration_plan = None
        self.staging_result = None
        self.reverification_report = None

        self.details = tk.Text(detail_tab, wrap="word", height=20, relief="flat", padx=10, pady=10)
        self.details.pack(fill="both", expand=True)
        self._set_details(
            "使用说明\n\n"
            "1. 点击“一键全面分析”。\n"
            "2. 查看 C 盘容量、空间分类和瘦身建议。\n"
            "3. 选择建议可查看依据、风险和操作影响。\n"
            "4. 导出 JSON 报告，供后续复核和开发使用。\n\n"
            "安全边界\n"
            "• 当前版本只扫描、分析、记录空间变化，不会删除文件。\n"
            "• 不会自动关闭休眠、清理 WinSxS、压缩文件或搬迁软件。\n"
            "• 微信、QQ聊天资料、个人文件及未知目录默认保护。\n"
            "• 候选逻辑大小不等于保证可释放空间。\n"
        )
        self._poll_after_id = self.root.after(150, self._poll_events)
        self._after_ids.append(self.root.after(220, self.refresh_cleanup_history))
        self._after_ids.append(self.root.after(250, self.refresh_system_change_history))
        self.root.after_idle(self._apply_responsive_geometry)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _sync_scroll_region(self, _event=None):
        bbox = self.scroll_canvas.bbox("all")
        if bbox:
            self.scroll_canvas.configure(scrollregion=bbox)

    def _sync_content_width(self, event=None):
        width = max(int(event.width), 1) if event is not None else max(self.scroll_canvas.winfo_width(), 1)
        self.scroll_canvas.itemconfigure(self._content_window, width=width)
        self._sync_scroll_region()
        self._sync_wrap_lengths(width)

    def _sync_wrap_lengths(self, width: int):
        """Keep wrapped labels readable when the window is resized."""
        usable = max(360, int(width) - 80)
        stack = [self.content_frame]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            try:
                if widget.winfo_class() in ("Label", "Text"):
                    current = widget.cget("wraplength")
                    if current and int(current) > 0:
                        widget.configure(wraplength=usable)
            except Exception:
                continue

    def _scroll_with_wheel(self, event):
        try:
            if event.widget.winfo_toplevel() is not self.root:
                return
        except Exception:
            return
        delta = int(getattr(event, "delta", 0))
        if not delta:
            return
        self.scroll_canvas.yview_scroll(-1 if delta > 0 else 1, "units")

    def _apply_responsive_geometry(self):
        """Size the window to the real content, bounded by the screen."""
        try:
            self.root.update_idletasks()
            required_width = self.content_frame.winfo_reqwidth() + 48
            required_height = self.content_frame.winfo_reqheight() + 48
            screen_width = self.root.winfo_screenwidth()
            screen_height = self.root.winfo_screenheight()
            width = min(max(1120, required_width), max(900, screen_width - 80))
            height = min(max(760, required_height), max(650, screen_height - 140))
            self.root.geometry(f"{width}x{height}")
            self.root.minsize(min(900, width), min(650, height))
        except Exception:
            self.root.geometry("1120x760")
            self.root.minsize(900, 650)

    def refresh_recovery_capacity(self):
        """Read restore points and shadow copy storage without changing anything."""
        if getattr(self, "recovery_loading", False):
            return
        self.recovery_loading = True
        self.recovery_status.set("正在读取系统还原点与卷影副本占用…")
        threading.Thread(target=self._recovery_capacity_worker, daemon=True).start()

    def _recovery_capacity_worker(self):
        try:
            restore = list_restore_points()
            vss = inspect_vss_storage()
            self.events.put(("recovery_capacity", {"restore": restore, "vss": vss}))
        except Exception as exc:
            self.events.put(("recovery_capacity", {"error": repr(exc)}))

    def _format_recovery_capacity(self, payload: dict) -> str:
        if payload.get("error"):
            return f"读取失败：{payload['error']}"
        restore = payload.get("restore") or {}
        vss = payload.get("vss") or {}
        lines: list[str] = []
        if restore.get("supported") is False:
            lines.append("系统还原点：当前系统不支持读取。")
        elif restore.get("system_protection_disabled") or restore.get("protection_enabled") is False:
            lines.append("系统还原点：系统保护未启用；不会自动开启。请先在 Windows 系统保护界面评估设置，再创建新的还原点。")
        elif restore.get("protection_enabled") is None:
            lines.append("系统还原点：系统保护状态无法确认；请在 Windows 系统保护界面核实，不要据此清理。")
        else:
            count = int(restore.get("count") or 0)
            points = restore.get("restore_points") or []
            if count and points:
                newest = points[0]
                lines.append(
                    f"系统还原点：{count} 个，最近一个「{newest.get('description') or '未命名'}」"
                    f"（{newest.get('created_at')}）。建议保留最近 3 个。"
                )
            else:
                lines.append("系统保护已启用，但当前没有可读取的还原点。")
        volumes = vss.get("volumes") or []
        if volumes:
            parts = []
            for volume in volumes:
                drive = volume.get("drive") or "未知卷"
                if volume.get("protection_status") == "UNKNOWN":
                    parts.append(f"{drive} 分区保护状态未知（暂不列为可回收）")
                elif volume.get("recovery_partition"):
                    parts.append(f"{drive} 恢复分区（已识别并保护，不参与清理）")
                else:
                    used = volume.get("used_bytes")
                    maximum = volume.get("maximum_bytes")
                    parts.append(
                        f"{drive} 已用 {format_bytes(used) if used is not None else '未知'}"
                        f" / 上限 {format_bytes(maximum) if maximum is not None else '未知'}"
                    )
            lines.append("卷影副本存储：" + "；".join(parts) + "。")
        else:
            lines.append("卷影副本存储：未读取到关联卷。")
        recovery_inventory = (vss.get("recovery_protection") or {}).get("inventory_status")
        if recovery_inventory == "UNKNOWN":
            lines.append("恢复分区识别：未能核实分区表；相关空间暂不列为可回收，请先在 Windows 磁盘管理中核对。")
        elif recovery_inventory == "VERIFIED":
            protected_count = len((vss.get("recovery_protection") or {}).get("protected_partitions") or [])
            lines.append(f"恢复分区识别：已核验 {protected_count} 个受保护分区（不参与清理）。")
        policy = (vss.get("retention_policy") or {}).get("action")
        if policy:
            lines.append(f"保留策略：{policy}")
        lines.append("恢复环境与 OEM 恢复内容受保护，本工具不提供删除恢复映像或恢复分区的操作。")
        return "\n".join(lines)

    def _set_details(self, text: str):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.scan_progress.start(12)
        self.scan_progress_text.set("正在准备扫描…")
        self.status.set("正在全面分析 C 盘：扫描文件、识别缓存候选并计算瘦身建议。此过程只读，不修改文件。")
        threading.Thread(target=self._analysis_worker, daemon=True).start()

    def _analysis_worker(self):
        try:
            report = build_readonly_analysis(
                "C:/",
                progress_callback=lambda payload: self.events.put(("scan_progress", payload))
            )
            self.events.put(("success", report))
        except Exception as exc:
            import traceback
            frame = traceback.extract_tb(exc.__traceback__)[-1]
            self.events.put(("error", f"全面分析 · {Path(frame.filename).name} 第{frame.lineno}行 · {frame.name} · {exc!r}"))

    def _poll_events(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "recovery_capacity":
                    self.recovery_loading = False
                    self.recovery_status.set(self._format_recovery_capacity(payload))
                    continue
                if kind == "scan_progress":
                    self.scan_progress_text.set(
                        f"已检查 {payload.get('processed_entries', 0):,} 项｜"
                        f"文件 {payload.get('file_count', 0):,}｜"
                        f"目录 {payload.get('directory_count', 0):,}｜"
                        f"异常 {payload.get('error_count', 0):,}｜"
                        f"耗时 {payload.get('elapsed_seconds', 0)} 秒\n"
                        f"当前目录：{payload.get('current_path', '')}"
                    )
                    continue
                if kind == "temp_cleanup_progress":
                    total = int(payload.get("total", 0) or 0)
                    processed = int(payload.get("processed", 0) or 0)
                    self.scan_progress.stop()
                    self.scan_progress.configure(mode="determinate", maximum=max(total, 1), value=processed)
                    self.scan_progress_text.set(
                        f"清理进度：{processed:,}/{total:,}｜"
                        f"已删除 {payload.get('removed', 0):,}｜"
                        f"失败 {payload.get('failed', 0):,}｜"
                        f"已变化/跳过 {payload.get('changed', 0):,}\n"
                        f"当前文件：{payload.get('current_path', '')}"
                    )
                    self.status.set("正在逐项复核并处理预览中的临时文件；关闭窗口不会自动撤销已完成的删除。")
                    continue
                self.scanning = False
                self.scan_button.configure(state="normal")
                self.scan_progress.stop()
                if kind == "success":
                    self.scan_progress_text.set("扫描完成")
                    self._load_analysis(payload)
                    if payload.get("analysis_warnings"):
                        self.scan_progress_text.set("磁盘统计已保留，以下专项未完成：" + "、".join(payload["analysis_warnings"]))
                elif kind == "error":
                    self.scan_progress.stop()
                    self.scan_progress.configure(mode="indeterminate", value=0)
                    if hasattr(self, "temp_cleanup_button"):
                        self.temp_cleanup_button.configure(state="normal")
                    self.scan_progress_text.set("任务未完成")
                    self.status.set(f"任务失败：{payload}")
                elif kind == "single_file_migration_success":
                    output = Path.cwd() / "cdrive-master-single-file-migration.json"
                    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    if payload.get("status") == "COPIED_AND_VERIFIED":
                        self.large_file_detail.set(
                            f"跨盘副本已校验：\\n{payload['target']}\\n"
                            f"大小：{format_bytes(payload['size_bytes'])}\\n"
                            f"SHA-256：{payload['sha256']}\\n"
                            "原文件仍保留，尚未释放 C 盘空间。请先确认目标副本可正常打开并有独立备份。"
                        )
                        self.status.set(f"文件副本已校验；原件未删除。报告：{output}")
                    else:
                        self.large_file_detail.set(
                            f"复制未通过：{payload.get('error', '未知错误')}\\n"
                            f"目标：{payload.get('target', '')}\\n原文件未删除。"
                        )
                        self.status.set(f"文件复制/校验失败；源文件保留。报告：{output}")
                elif kind == "migration_plan_success":
                    self.migration_plan = payload
                    self.stage_migration_button.configure(
                        state="normal" if payload.get("capacity_ok") and not payload.get("rejected") else "disabled"
                    )
                    self.migration_summary.set(
                        f"预检完成：{payload['file_count']:,} 个文件，"
                        f"{format_bytes(payload['total_bytes'])}；目标可用 {format_bytes(payload['target_free_bytes'])}；"
                        f"所需空间含余量 {format_bytes(payload['required_free_bytes'])}；"
                        f"容量：{'通过' if payload['capacity_ok'] else '不足'}；"
                        f"拒绝/异常：{len(payload['rejected'])}。"
                    )
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert(
                        "1.0",
                        "源目录：\\n" + payload["source"] +
                        "\\n\\n目标父目录：\\n" + payload["target_parent"] +
                        "\\n\\n目标目录：\\n" + str(Path(payload["target_parent"]) / payload["target_name"]) +
                        "\\n\\n安全说明：\\n" + payload["notice"] +
                        "\\n\\n拒绝/异常项目：\\n" +
                        json.dumps(payload["rejected"][:100], ensure_ascii=False, indent=2)
                    )
                    self.status.set("迁移预检完成；未复制或修改任何文件。")
                elif kind == "migration_stage_success":
                    self.staging_result = payload if payload.get("status") == "STAGED_AND_VERIFIED" else None
                    self.verify_migration_button.configure(
                        state="normal" if self.staging_result else "disabled"
                    )
                    self.browser_health_button.configure(
                        state="normal" if self.staging_result else "disabled"
                    )
                    self.stage_migration_button.configure(state="disabled")
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(payload, ensure_ascii=False, indent=2))
                    self.migration_summary.set(
                        f"复制结果：{payload.get('status')}；已校验 {len(payload.get('verified_files', []))} 个文件。"
                    )
                    self.status.set("复制/校验阶段结束；源数据仍保留在原位置，尚未切换路径。")
                elif kind == "migration_reverify_success":
                    self.reverification_report = payload
                    self.release_review_button.configure(
                        state="normal" if payload.get("ready_for_manual_release_review") else "disabled"
                    )
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(payload, ensure_ascii=False, indent=2))
                    self.verify_migration_button.configure(
                        state="normal" if self.staging_result else "disabled"
                    )
                    if payload.get("ready_for_manual_release_review"):
                        self.migration_summary.set(
                            "复核通过：源/目标文件集合及 SHA-256 一致，Restart Manager 未报告占用。"
                            "仅可进入人工释放评估；本版本不会删除源数据。"
                        )
                    else:
                        self.migration_summary.set(
                            f"复核未通过：{payload.get('status')}。源数据保持不变，请检查明细。"
                        )
                    self.status.set("迁移副本复核结束；未删除或修改源数据。")
                elif kind == "temp_cleanup_success":
                    self.temp_cleanup_button.configure(state="normal")
                    self.scan_progress.configure(mode="indeterminate", value=0)
                    self.scan_progress_text.set("清理处理完成")
                    run_report = build_cleanup_run_report(payload, action="临时文件清理")
                    self.last_cleanup_run_report = run_report
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(run_report, ensure_ascii=False, indent=2))
                    measurement = payload.get("space_measurement", {})
                    delta = measurement.get("verified_free_space_delta_bytes")
                    measured_text = format_bytes(delta) if delta is not None else "未能核实"
                    self.migration_summary.set(
                        f"临时文件清理：{payload['status']}；删除 {payload['removed_file_count']:,} 个文件；"
                        f"逻辑大小 {format_bytes(payload['removed_logical_bytes'])}；"
                        f"卷可用空间净变化 {measured_text}；失败 {payload['failed_count']} 项。"
                    )
                    ledger_note = (
                        "历史记录已保存。" if run_report.get("ledger_recorded") or run_report.get("ledger_duplicate")
                        else f"历史记录保存失败：{run_report.get('ledger_error') or '未知原因'}"
                    )
                    self.status.set("临时文件清理结束；空间变化包含同期系统活动影响，不等同于清理单独收益。" + ledger_note)
                elif kind == "developer_cache_success":
                    self.developer_cache_button.configure(state="normal")
                    run_report = build_cleanup_run_report(payload, action=f"{payload.get('application', '开发工具')}缓存清理")
                    self.last_cleanup_run_report = run_report
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(run_report, ensure_ascii=False, indent=2))
                    delta=payload.get("actual_free_space_delta_bytes")
                    delta_text=format_bytes(delta) if delta is not None else "无法测量"
                    self.migration_summary.set(
                        f"{payload['application']} 官方缓存清理：{payload['status']}；实际空闲空间变化 {delta_text}。"
                    )
                    ledger_note = (
                        "历史记录已保存。" if run_report.get("ledger_recorded") or run_report.get("ledger_duplicate")
                        else f"历史记录保存失败：{run_report.get('ledger_error') or '未知原因'}"
                    )
                    self.status.set("开发工具缓存清理结束；请检查命令输出及实际空间变化。" + ledger_note)
                elif kind == "cache_cleanup_success":
                    self.cache_cleanup_button.configure(state="normal")
                    run_report = build_cleanup_run_report(payload, action=f"{payload.get('application', '应用')}缓存清理")
                    self.last_cleanup_run_report = run_report
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(run_report, ensure_ascii=False, indent=2))
                    self.migration_summary.set(
                        f"缓存清理：{payload['status']}；删除 {payload['removed_file_count']:,} 个文件；"
                        f"实际空闲空间变化 {format_bytes(payload['actual_free_space_delta_bytes'])}。"
                    )
                    ledger_note = (
                        "历史记录已保存。" if run_report.get("ledger_recorded") or run_report.get("ledger_duplicate")
                        else f"历史记录保存失败：{run_report.get('ledger_error') or '未知原因'}"
                    )
                    self.status.set("缓存清理操作结束；请检查报告中的失败项和实际空间变化。" + ledger_note)
                elif kind == "application_health_success":
                    self.browser_health_button.configure(
                        state="normal" if self.staging_result else "disabled"
                    )
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(payload, ensure_ascii=False, indent=2))
                    output = self.filedialog.asksaveasfilename(
                        title="保存应用健康检查报告",
                        defaultextension=".json",
                        initialfile="cdrive-master-application-health.json",
                        filetypes=[("JSON 报告", "*.json")]
                    )
                    if output:
                        Path(output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                        self.migration_summary.set(
                            f"浏览器隔离检查：{payload['status']}；报告已保存。真实配置/生产工作负载尚未验证。"
                        )
                        self.status.set(f"隔离启动检查完成；报告：{output}")
                    else:
                        self.migration_summary.set("浏览器隔离检查完成；未保存报告，不具备源数据释放资格。")
                        self.status.set("隔离启动检查完成；未删除或切换任何数据。")
                elif kind == "cache_recovery_preview_success":
                    self.cache_recovery_plan = payload
                    self.cache_recovery_preview_button.configure(state="normal")
                    can_restore = payload.get("ready_for_recovery") is True and bool(payload.get("missing_files"))
                    self.cache_recovery_execute_button.configure(state="normal" if can_restore else "disabled")
                    summary = [
                        "缓存清理中断恢复预检",
                        f"事务状态：{payload.get('journal_status', 'UNKNOWN')}",
                        f"备份完整性：{payload.get('verified_backup_count', 0)}/{payload.get('manifest_count', 0)}",
                        f"原位置缺失文件：{len(payload.get('missing_files', []))}",
                        f"已经正确存在：{payload.get('already_restored_count', 0)}",
                        f"冲突文件：{len(payload.get('conflicts', []))}",
                        f"异常清单：{len(payload.get('invalid_entries', []))}",
                        f"待恢复数据量：{format_bytes(payload.get('recovery_bytes', 0))}",
                        "", "缺失文件：",
                    ]
                    summary.extend(f"- {row.get('relative_path')}｜{format_bytes(row.get('size_bytes', 0))}"
                                   for row in payload.get('missing_files', [])[:100])
                    if payload.get("conflicts"):
                        summary.extend(["", "冲突（不会覆盖）："])
                        summary.extend(f"- {row.get('relative_path')}｜{row.get('reason')}"
                                       for row in payload.get('conflicts', [])[:50])
                    if payload.get("invalid_entries"):
                        summary.extend(["", "异常（阻断恢复）："])
                        summary.extend(f"- {row.get('entry')}｜{row.get('reason')}"
                                       for row in payload.get('invalid_entries', [])[:50])
                    summary.extend(["", payload.get("notice", "")])
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", "\\n".join(summary))
                    self.migration_summary.set(
                        f"恢复预检：{'通过' if can_restore else '无需恢复或未通过'}；"
                        f"缺失 {len(payload.get('missing_files', []))} 个，冲突 {len(payload.get('conflicts', []))} 个。")
                    self.status.set("恢复预检完成；未修改源文件或备份。")
                    output = self.filedialog.asksaveasfilename(
                        title="保存恢复预检报告", defaultextension=".json",
                        initialfile="cdrive-master-cache-recovery-preview.json",
                        filetypes=[("JSON 报告", "*.json")])
                    if output:
                        Path(output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                elif kind == "cache_recovery_execute_success":
                    self.cache_recovery_plan = None
                    self.cache_recovery_execute_button.configure(state="disabled")
                    self.cache_recovery_preview_button.configure(
                        state="normal" if self.cache_recovery_journal else "disabled")
                    self.migration_details.delete("1.0", "end")
                    self.migration_details.insert("1.0", json.dumps(payload, ensure_ascii=False, indent=2))
                    self.migration_summary.set(
                        f"恢复结果：{payload.get('status')}；成功恢复 {payload.get('restored_count', 0)} 个文件；"
                        f"失败 {len(payload.get('failed', []))} 个；备份保留。")
                    self.status.set("恢复事务结束；请保留备份并检查结果报告。")
                    output = self.filedialog.asksaveasfilename(
                        title="保存恢复执行报告", defaultextension=".json",
                        initialfile="cdrive-master-cache-recovery-result.json",
                        filetypes=[("JSON 报告", "*.json")])
                    if output:
                        Path(output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                elif kind == "software_residue_success":

                    output = Path.cwd() / "cdrive-master-software-residue.json"
                    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    rows = payload.get("unregistered_folder_candidates", [])
                    summary = [
                        "软件卸载残留初筛（只读）",
                        f"注册表应用记录：{payload.get('registry_app_count', 0)}",
                        f"疑似未登记目录：{len(rows)}",
                        f"候选目录逻辑大小：{format_bytes(payload.get('candidate_logical_bytes', 0))}",
                        f"疑似失效卸载记录：{len(payload.get('stale_uninstall_entries', []))}",
                        "",
                        "占用较大的候选目录：",
                    ]
                    for row in rows[:30]:
                        summary.append(
                            f"- {format_bytes(row['logical_bytes'])}｜{row['path']}｜"
                            f"{row['age_days_since_directory_change']} 天未变更（不等于未使用）"
                        )
                    summary.extend([
                        "",
                        "安全说明：未登记目录可能是便携软件、游戏库、插件或用户资料；不得据此直接删除。",
                        f"报告：{output}",
                    ])
                    self.app_cache_detail.set("\\n".join(summary))
                    self.status.set("软件残留初筛完成；只生成报告，未修改文件或注册表。")
                elif kind == "duplicate_success":
                    self.duplicate_report = payload
                    for item in self.duplicate_tree.get_children():
                        self.duplicate_tree.delete(item)
                    for index, row in enumerate(payload.get("duplicate_groups", [])):
                        self.duplicate_tree.insert(
                            "", "end", iid=str(index),
                            values=(
                                format_bytes(row.get("size_each_bytes")),
                                row.get("file_count"),
                                format_bytes(row.get("theoretical_reclaim_upper_bytes")),
                                row.get("files", [{}])[0].get("path", ""),
                            )
                        )
                    self.duplicate_summary.set(
                        f"查重完成：{payload['duplicate_group_count']} 组完全重复文件；"
                        f"理论可回收上限 {format_bytes(payload['theoretical_reclaim_upper_bytes'])}；"
                        f"已哈希 {format_bytes(payload['bytes_hashed'])}。"
                        f"截断：{'是' if payload['truncated'] else '否'}。"
                    )
                    output = Path.cwd() / "cdrive-master-duplicates.json"
                    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    self.status.set(f"查重完成；报告已保存至 {output}")
                else:
                    self.status.set("分析失败。")
                    self.messagebox.showerror("分析失败", str(payload))
        except queue.Empty:
            pass
        if not self._closed:
            self._poll_after_id = self.root.after(150, self._poll_events)

    def create_prechange_restore_point(self):
        plan = build_restore_point_plan()
        if not plan.get("supported"):
            self.messagebox.showwarning("当前系统不支持", "此功能仅支持 Windows。")
            return
        ok = self.messagebox.askyesno(
            "创建系统还原点",
            "将通过 Windows 官方机制创建一个新的系统还原点。\n\n"
            "不会删除旧还原点，也不会更改系统保护设置。\n"
            "还原点不能替代个人文件备份。\n\n是否继续？"
        )
        if not ok:
            return
        try:
            result = create_restore_point(
                plan, confirmation=RESTORE_POINT_CONFIRM_TOKEN
            )
        except Exception as exc:
            self.messagebox.showerror("创建还原点失败", str(exc))
            return
        if result.get("status") == "SUCCEEDED":
            self.messagebox.showinfo("还原点创建命令已完成", result.get("notice", "请检查系统保护页面。"))
        else:
            detail = result.get("stderr") or result.get("error") or result.get("notice", "未知错误")
            self.messagebox.showwarning("还原点未能确认创建", f"{detail}\n\n{result.get('notice','')}")
    def _render_system_governance(self, report: dict):
        advice = build_system_governance_advice(report)
        advice_tree = getattr(self, "system_governance_advice_tree", None)
        if advice_tree is not None:
            for item in advice_tree.get_children():
                advice_tree.delete(item)
            for row in advice.get("items", []):
                estimate = row.get("estimate_type")
                amount = row.get("space_estimate_bytes")
                if estimate == "UPPER_BOUND_NOT_GUARANTEED" and isinstance(amount, int):
                    estimate_text = f"理论上限 {format_bytes(amount)}"
                elif estimate == "UNKNOWN":
                    estimate_text = "未知，不估算"
                elif estimate == "MEASURED_ZERO":
                    estimate_text = "无可释放空间"
                else:
                    estimate_text = "受保护 / 不计入释放"
                advice_tree.insert(
                    "", "end",
                    values=(row.get("title", ""), row.get("evidence", ""),
                            estimate_text, row.get("risk", ""),
                            row.get("action", ""))
                )
        notice_var = getattr(self, "system_governance_advice_notice", None)
        if notice_var is not None:
            notice_var.set(
                f"当前可保证释放：{format_bytes(advice.get('guaranteed_reclaimable_bytes', 0))}；"
                f"已识别候选理论上限：{format_bytes(advice.get('candidate_upper_bound_bytes', 0))}。"
                "理论上限不是承诺；系统还原、虚拟内存和 WinRE 不计作可安全释放空间。"
            )
        tree = self.system_governance_tree
        for item in tree.get_children():
            tree.delete(item)

        def add(item, state, usage="", location="", detail=""):
            tree.insert("", "end", values=(item, state, usage, location, detail))

        hiber = report.get("hiberfil", {})
        hiber_size = hiber.get("size_bytes")
        add("休眠文件 hiberfil.sys", hiber.get("status", "未知"),
            format_bytes(hiber_size) if isinstance(hiber_size, int) else "未知",
            hiber.get("path", ""), "可评估休眠模式；关闭会影响休眠/可能影响快速启动。")

        pagefile = report.get("pagefile", {})
        page_entries = pagefile.get("entries", [])
        page_settings = report.get("pagefile_settings", {})
        page_locations = "; ".join(x.get("name", "") for x in page_entries if x.get("name"))
        auto_managed = page_settings.get("automatic_managed")
        auto_text = "系统自动管理" if auto_managed is True else ("手动配置" if auto_managed is False else "管理方式未知")
        allocated = pagefile.get("total_allocated_mb")
        add("虚拟内存 pagefile.sys", pagefile.get("status", "未知"),
            f"{allocated:,} MB" if isinstance(allocated, int) else "占用未知",
            page_locations or "位置未知",
            f"{auto_text}；迁移前需检查崩溃转储和目标卷。")

        shadow = report.get("shadow_storage", {})
        shadow_entries = shadow.get("entries", [])
        if shadow_entries:
            for entry in shadow_entries:
                usage = (
                    f"已用 {format_bytes(entry.get('used_bytes', 0))} / "
                    f"上限 {format_bytes(entry.get('maximum_bytes', 0))}"
                    if entry.get("parsed") else "配额信息未完整解析"
                )
                add(
                    "系统还原/卷影副本空间",
                    shadow.get("parse_status", shadow.get("status", "未知")),
                    usage,
                    entry.get("for_volume", ""),
                    "减少配额可能删除旧恢复快照；当前只分析，不自动缩减。"
                )
        else:
            add("系统还原/卷影副本空间", shadow.get("status", "未知"),
                "未能可靠解析", "", shadow.get("parse_notice", "只读读取 vssadmin 空间配额信息。"))
        points = report.get("restore_points", {})
        add("系统还原点", points.get("status", "未知"),
            f"{len(points.get('entries', []))} 个",
            "", "不自动删除；需保护最近可用恢复点。")
        copies = report.get("shadow_copies", {})
        add("卷影副本", copies.get("status", "未知"),
            "详见查询结果", "", "只读枚举现有快照，不执行删除。")

        winre = report.get("winre", {})
        winre_text = (
            f"{winre.get('health', 'UNKNOWN')}；"
            f"恢复分区 {winre.get('recovery_partition_count', 0)} 个"
        )
        location = winre.get("winre_location") or ""
        add("Windows 恢复环境 WinRE", winre.get("health", winre.get("status", "未知")),
            winre_text, location, winre.get("notice", "恢复环境状态未知；不得删除恢复分区。"))

        statuses = [x.get("status", "未知") for x in
                    (hiber, pagefile, page_settings, shadow, points, copies)]
        statuses.append(winre.get("health", winre.get("status", "未知")))
        available = sum(1 for x in statuses if x not in {"UNSUPPORTED_PLATFORM", "未知", "FAILED", "LAUNCH_FAILED", "TIMEOUT", "PARSE_FAILED"})
        dashboard = build_system_governance_dashboard(report, advice)
        counts = dashboard.get("counts", {})
        self.system_governance_summary.set(
            f"{dashboard.get('headline')}｜检查 {counts.get('components_checked', 0)} 项，"
            f"需检查 {counts.get('needs_check', 0)} 项，人工复核 {counts.get('manual_review', 0)} 项。\n"
            f"可保证释放：{format_bytes(dashboard.get('guaranteed_reclaimable_bytes', 0))}；"
            f"候选理论上限：{format_bytes(dashboard.get('candidate_upper_bound_bytes', 0))}。"
            "理论上限不是承诺；WinRE、分页文件和还原保护不作为普通垃圾清理。"
        )
        self._system_governance_dashboard = dashboard
        self.system_governance_notice.set(
            "注意：WinRE 恢复映像/分区必须保留；分页文件迁移需兼顾崩溃转储；"
            "系统还原点与卷影副本属于恢复保障；缩减配额可能删除旧快照。当前结果用于决策，不等于可释放空间。"
        )

    def export_system_governance_report(self):
        """Export the latest read-only governance evidence as JSON."""
        report = self.last_report or {}
        storage = report.get("system_storage")
        if not isinstance(storage, dict):
            self.messagebox.showinfo("尚无诊断结果", "请先运行一次全面体检，再导出系统治理诊断。")
            return
        advice = build_system_governance_advice(storage)
        dashboard = build_system_governance_dashboard(storage, advice)
        payload = {
            "product": "C Drive Master",
            "report_type": "read-only-system-governance",
            "dashboard": dashboard,
            "raw_system_storage_evidence": storage,
            "advice": advice,
            "notice": "只读诊断导出，不代表执行过任何系统修改或清理。",
        }
        path = self.filedialog.asksaveasfilename(
            title="导出系统治理诊断",
            defaultextension=".json",
            filetypes=[("JSON 报告", "*.json")],
            initialfile="CDriveMaster-System-Governance-Report.json",
        )
        if not path:
            return
        try:
            Path(path).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except OSError as exc:
            self.messagebox.showerror("导出失败", f"无法写入报告：{exc}")
            return
        self.messagebox.showinfo("导出完成", f"系统治理诊断已导出：\n{path}")

    def _render_tencent_inventory(self, inventory: dict):
        rows = inventory.get("findings", [])
        self.tencent_rows = rows
        for item in self.tencent_tree.get_children():
            self.tencent_tree.delete(item)
        for index, row in enumerate(rows[:300]):
            self.tencent_tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("application", ""),
                    row.get("account_label", ""),
                    row.get("category", ""),
                    format_bytes(row.get("logical_bytes", 0)),
                    f"{int(row.get('files', 0)):,}",
                    row.get("risk", "未知"),
                    row.get("path", ""),
                )
            )
        totals = inventory.get("totals", {})
        if inventory.get("truncated"):
            completeness = "扫描达到上限，结果不完整；未列出的数据不可视为不存在。"
        else:
            completeness = "本次扫描未达到条目上限。"
        self.tencent_summary.set(
            f"识别账号目录 {totals.get('account_count', 0)} 个；"
            f"分类 {totals.get('category_count', 0)} 项；"
            f"文件 {totals.get('file_count', 0):,} 个；"
            f"逻辑占用 {format_bytes(totals.get('logical_bytes', 0))}。"
            f"扫描条目 {inventory.get('scanned_entries', 0):,}；"
            f"异常 {len(inventory.get('issues', []))} 项。{completeness}"
        )
        self.tencent_detail.set(inventory.get("notice", "只读分析；未执行清理或迁移。"))

    def _render_directory_inventory(self, inventory: dict):
        self.directory_rows = list(inventory.get("findings", []))
        self._apply_directory_inventory_filter()
        canvas = self.directory_canvas
        canvas.delete("all")
        width = max(600, canvas.winfo_width())
        height = 260
        canvas.configure(height=height)
        chart_rows = sorted(
            self.directory_rows,
            key=lambda row: int(row.get("bytes", 0) or 0),
            reverse=True,
        )[:10]
        max_bytes = max([int(row.get("bytes", 0) or 0) for row in chart_rows] or [1])
        canvas.create_text(14, 12, anchor="nw", text="高占用目录排行（前 10 项）", fill="#243247",
                           font=("Microsoft YaHei UI", 10, "bold"))
        for index, row in enumerate(chart_rows):
            y = 42 + index * 21
            label = str(row.get("category", ""))[:18]
            value = int(row.get("bytes", 0) or 0)
            bar_left = 190
            bar_right = max(bar_left + 2, width - 120)
            bar_width = int((bar_right - bar_left) * value / max_bytes) if max_bytes else 0
            canvas.create_text(12, y + 7, anchor="w", text=label, fill="#344256",
                               font=("Microsoft YaHei UI", 8))
            canvas.create_rectangle(bar_left, y, bar_right, y + 13, fill="#edf1f6", outline="")
            if bar_width:
                canvas.create_rectangle(bar_left, y, bar_left + bar_width, y + 13,
                                        fill="#4d83c6", outline="")
            canvas.create_text(width - 8, y + 7, anchor="e", text=format_bytes(value),
                               fill="#344256", font=("Microsoft YaHei UI", 8))
        overlap_note = "目录可能嵌套，行间占用不可相加。"
        if inventory.get("truncated"):
            overlap_note += " 扫描达到条目上限，结果不完整。"
        canvas.create_text(12, height - 8, anchor="sw", text=overlap_note,
                           fill="#8a5a20", font=("Microsoft YaHei UI", 8))
        self.directory_inventory_notice.set(
            f"发现 {len(self.directory_rows)} 个已识别目录；可搜索和排序，最多显示 200 项。"
            f"扫描条目 {int(inventory.get('scanned_entries', 0)):,}；"
            f"异常 {len(inventory.get('issues', []))} 项。仅元数据扫描，不读取文件内容。"
        )

    def _apply_directory_inventory_filter(self):
        tree = getattr(self, "directory_tree", None)
        if tree is None:
            return
        rows = build_directory_inventory_view(
            self.directory_rows,
            query=self.directory_query_var.get(),
            sort_by=self.directory_sort_var.get(),
            descending=self.directory_descending_var.get(),
            limit=200,
        )
        self.directory_visible_rows = rows
        for item in tree.get_children():
            tree.delete(item)
        for index, row in enumerate(rows):
            tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("category", ""),
                    format_bytes(row.get("bytes", 0)),
                    f"{int(row.get('files', 0)):,}",
                    f"{int(row.get('directories', 0)):,}",
                    row.get("risk", "未知"),
                    row.get("path", ""),
                )
            )
        self.directory_detail.set(
            f"当前显示 {len(rows)} / {len(self.directory_rows)} 个目录。"
            "占用统计为目录逻辑大小，父子目录可能重复；大占用不代表可清理。"
        )

    def _show_directory_detail(self, _event=None):
        selected = self.directory_tree.selection()
        if not selected:
            return
        try:
            row = self.directory_visible_rows[int(selected[0])]
        except (ValueError, IndexError):
            return
        self.directory_detail.set(
            f"{row.get('category', '')}｜{format_bytes(row.get('bytes', 0))}｜"
            f"文件 {int(row.get('files', 0)):,} 个｜子目录 {int(row.get('directories', 0)):,} 个\\n"
            f"完整路径：{row.get('path', '')}\\n"
            f"风险：{row.get('risk', '未知')}；建议：{row.get('recommendation', '先人工核实用途。')}\\n"
            "安全提示：目录占用可能与父级/子级重叠；不代表可以删除或搬迁。"
        )

    def _copy_directory_path(self):
        selected = self.directory_tree.selection()
        if not selected:
            self.messagebox.showinfo("尚未选择目录", "请先选择一条目录记录。")
            return
        try:
            row = self.directory_visible_rows[int(selected[0])]
            path = str(row.get("path", ""))
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
            self.directory_detail.set(f"已复制目录路径：{path}")
        except (ValueError, IndexError, tk.TclError) as exc:
            self.messagebox.showerror("复制失败", str(exc))

    def _draw_category_chart(self, _event=None):
        canvas = getattr(self, "category_chart", None)
        if canvas is None:
            return
        canvas.delete("all")
        width = max(500, canvas.winfo_width())
        rows = list(getattr(self, "category_chart_rows", [])[:8])
        height = 250
        if not rows:
            canvas.create_text(
                16, 22, anchor="nw", text="完成体检后显示 C 盘空间分类分布。",
                fill="#526174", font=("Microsoft YaHei UI", 10)
            )
            return
        max_bytes = max(int(row.get("size_bytes", 0) or 0) for row in rows) or 1
        left, right = 235, width - 130
        chart_width = max(80, right - left)
        palette = ["#477fbd", "#579b87", "#c18a42", "#8171b5",
                   "#4f9bb2", "#b56c6c", "#87964f", "#7b8796"]
        canvas.create_text(
            14, 10, anchor="nw", text="占用最高的 8 个分类（逻辑文件大小）",
            fill="#263548", font=("Microsoft YaHei UI", 10, "bold")
        )
        for index, row in enumerate(rows):
            y = 42 + index * 24
            label = str(row.get("name", ""))[:28]
            value = max(0, int(row.get("size_bytes", 0) or 0))
            bar_width = int(chart_width * value / max_bytes)
            canvas.create_text(
                14, y + 7, anchor="w", text=label,
                fill="#344256", font=("Microsoft YaHei UI", 8)
            )
            canvas.create_rectangle(
                left, y, left + chart_width, y + 14, fill="#edf1f6", outline=""
            )
            if bar_width:
                canvas.create_rectangle(
                    left, y, left + bar_width, y + 14,
                    fill=palette[index % len(palette)], outline=""
                )
            canvas.create_text(
                width - 12, y + 7, anchor="e", text=format_bytes(value),
                fill="#344256", font=("Microsoft YaHei UI", 8)
            )
        canvas.create_text(
            14, height - 8, anchor="sw",
            text="分类按扫描路径归类；逻辑大小不等于可释放空间。",
            fill="#8a5a20", font=("Microsoft YaHei UI", 8)
        )

    def _load_analysis(self, report: dict):
        self.last_report = report
        self._render_directory_inventory(report.get("directory_inventory", {}))
        self._render_tencent_inventory(report.get("tencent_data_inventory", {}))
        self._render_system_governance(report.get("system_storage", {}))
        scan = report.get("scan", {})
        summary = summarize_scan(scan)
        dashboard = build_dashboard_summary(report)
        queue_report = report.get("action_queue") or build_action_queue(
            report.get("opportunities", {}), limit=20
        )
        report["action_queue"] = queue_report
        self.action_plan = build_one_click_slimming_plan(report)
        cleanup_history = report.get("cleanup_history") or {}
        history_events = cleanup_history.get("events", []) if isinstance(cleanup_history, dict) else []
        self.cleanup_task_center = build_cleanup_task_center(self.action_plan, history_events)
        self.action_plan["task_center"] = self.cleanup_task_center
        self._render_cleanup_task_center(self.cleanup_task_center)
        report["one_click_slimming_plan"] = self.action_plan
        self.guided_workflow = build_guided_slimming_workflow(self.action_plan)
        report["guided_slimming_workflow"] = self.guided_workflow
        category_counts = self.action_plan.get("category_counts", {})
        system_lane = self.action_plan.get("system_governance", {})
        self.action_plan_notice.set(
            f"瘦身引导：{self.guided_workflow['next_step']} "
            f"低/中风险待复核 {self.guided_workflow['low_or_medium_risk_count']} 项；"
            f"高风险/未知 {self.guided_workflow['higher_or_unknown_risk_count']} 项。"
            f"\n一键瘦身计划：{self.action_plan['item_count']} 项文件候选待分阶段复核；"
            f"缓存 {category_counts.get('CACHE_REVIEW', 0)} 项、临时文件 "
            f"{category_counts.get('TEMP_REVIEW', 0)} 项、系统维护 "
            f"{category_counts.get('WINDOWS_MAINTENANCE', 0) + category_counts.get('SYSTEM_DECISION', 0)} 项。"
            f"另有系统治理项目 {system_lane.get('item_count', 0)} 项"
            f"（其中 {system_lane.get('protected_item_count', 0)} 项受保护），不计入可释放空间。"
            f"统一任务中心：待复核 {self.cleanup_task_center['waiting_review_count']} 项，"
            f"范围冲突 {self.cleanup_task_center['overlapping_scope_task_count']} 项；"
            "候选大小不累加，已验证净释放量仍以实测为准。"
        )
        first_action = (queue_report.get("items") or [None])[0]
        if first_action:
            self.next_action_var.set(
                f"下一步：{self.guided_workflow['next_step']} "
                f"（候选队列首项：{first_action['title']}｜风险：{first_action['risk']}）"
            )
        else:
            self.next_action_var.set(f"下一步：{self.guided_workflow['next_step']}")
        self.dashboard_vars["cache_count"].set(f"{dashboard['cache_candidate_count']:,}")
        self.dashboard_vars["candidate_size"].set(format_bytes(dashboard["candidate_logical_bytes"]))
        self.dashboard_vars["opportunity_count"].set(f"{dashboard['opportunity_count']:,}")
        history = report.get("cleanup_history") or read_cleanup_history_dashboard()
        verified = history.get("verified_net_free_delta_bytes")
        self.dashboard_vars["verified_reclaim"].set(format_bytes(verified))
        history_line = (
            f"历史清理：{history['event_count']} 笔事务；"
            f"成功实测 {history['successful_measured_event_count']} 笔；"
            f"失败 {history['failed_event_count']} 笔；未测量 {history['unmeasured_event_count']} 笔。"
            if history.get("available") else history.get("notice", "历史账本不可用。")
        )
        self.dashboard_notice.set(dashboard["notice"] + "\\n" + history_line)
        for key, value in summary.items():
            self.metric_vars[key].set(value)

        for tree in (self.category_tree, self.opportunity_tree):
            for item in tree.get_children():
                tree.delete(item)

        for item in self.app_cache_tree.get_children():
            self.app_cache_tree.delete(item)
        app_rows = report.get("application_cache", {}).get("applications", [])
        for index, row in enumerate(app_rows):
            self.app_cache_tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("application", ""),
                    format_bytes(row.get("candidate_logical_bytes", 0)),
                    f"{int(row.get('candidate_files', 0)):,}",
                    row.get("process_state", "未知"),
                    "可进入人工复核" if row.get("can_consider_quarantine") else "暂不建议处理",
                )
            )

        for item in self.dev_cache_tree.get_children():
            self.dev_cache_tree.delete(item)
        dev_rows = report.get("developer_cache", {}).get("package_managers", [])
        for index, row in enumerate(dev_rows):
            measured = row.get("measurement") or {}
            self.dev_cache_tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("tool", ""),
                    row.get("path") or "未定位",
                    format_bytes(measured.get("logical_bytes")),
                    row.get("path_state", ""),
                )
            )

        self.category_chart_rows = list(scan.get("categories", []))
        self._draw_category_chart()
        for row in scan.get("categories", []):
            self.category_tree.insert(
                "", "end",
                values=(
                    row.get("name", ""),
                    format_bytes(row.get("size_bytes", 0)),
                    f"{int(row.get('file_count', 0)):,}",
                )
            )

        self.large_file_rows = report.get("large_file_review", {}).get("files", [])
        for item in self.large_file_tree.get_children():
            self.large_file_tree.delete(item)
        group_counts = report.get("large_file_review", {}).get("groups", {})
        for index, row in enumerate(self.large_file_rows):
            age = row.get("age_days")
            age_text = f"{age} 天" if age is not None else "未知"
            self.large_file_tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("name", ""),
                    format_bytes(row.get("size_bytes")),
                    row.get("group", ""),
                    row.get("risk", "未知"),
                    age_text,
                    row.get("path", ""),
                )
            )
        group_summary = "；".join(
            f"{name}：{item['file_count']} 个 / {format_bytes(item['logical_bytes'])}"
            for name, item in group_counts.items()
        ) or "未发现可展示的大文件记录"
        self.large_file_summary.set(
            f"大文件体检：{len(self.large_file_rows)} 项（最多展示 100 项）。{group_summary}。"
            "用途初筛不等于无用判断；不自动删除或迁移。"
        )

        self.opportunity_rows = queue_report.get("items", [])
        for index, row in enumerate(self.opportunity_rows):
            self.opportunity_tree.insert(
                "", "end", iid=str(index),
                values=(
                    row.get("title", ""),
                    format_bytes(row.get("bytes_upper_bound")),
                    row.get("risk", "未知"),
                    row.get("score", 0),
                )
            )

        report["dashboard_summary"] = dashboard
        output = Path.cwd() / "cdrive-master-analysis.json"
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        self.status.set(
            f"分析完成：发现 {report.get('opportunities', {}).get('opportunity_count', 0)} 项建议；"
            f"报告已保存至 {output}"
        )
        unified = report.get("unified_review", {})
        unified_preview = "\\n".join(
            f"- [{row.get('risk', '未知')}] {row.get('title', '')}｜"
            f"{format_bytes(row.get('size_bytes')) if row.get('size_bytes') is not None else '未提供单文件大小'}"
            for row in unified.get("items", [])[:8]
        ) or "当前没有可展示的复核项目。"
        self._set_details(
            f"全面分析完成\\n\\n"
            f"统一复核队列：{unified.get('item_count', 0)} 项；精确文件 {unified.get('exact_file_count', 0)} 项；"
            f"路径重复证据 {unified.get('duplicate_path_evidence_skipped', 0)} 项已去重。\\n"
            f"精确文件逻辑大小（非释放量）：{format_bytes(unified.get('unique_exact_file_logical_bytes', 0))}\\n\\n"
            f"优先复核项目：\\n{unified_preview}\\n\\n"
            f"扫描耗时：{scan.get('scan_seconds', 0)} 秒\n"
            f"文件总数：{scan.get('totals', {}).get('file_count', 0):,}\n"
            f"目录总数：{scan.get('totals', {}).get('directory_count', 0):,}\n"
            f"扫描异常：{scan.get('totals', {}).get('error_count', 0):,}\n"
            f"缓存候选：{report.get('cleanup_preview', {}).get('candidate_count', 0):,} 个\n"
            f"候选逻辑大小：{format_bytes(report.get('cleanup_preview', {}).get('candidate_bytes'))}\n\n"
            "注意：候选逻辑大小不是保证释放量；WinSxS 释放量未知；"
            "本版本没有执行任何删除、压缩、迁移或系统设置修改。\\n"
            f"历史账本：{history.get('notice', '未提供')}\\n"
            f"C盘历史成功事务已归属净变化：{format_bytes(history.get('verified_net_free_delta_bytes'))}"
        )

    def choose_known_cache_profile(self):
        report = list_migratable_cache_profiles()
        candidates = report.get("candidates", [])
        if not candidates:
            self.messagebox.showinfo(
                "没有识别到可迁移缓存",
                "未发现符合白名单的浏览器、Adobe 或开发工具缓存目录。"
            )
            return
        picker = tk.Toplevel(self.root)
        picker.title("选择已识别的应用缓存目录")
        picker.geometry("940x380")
        ttk.Label(
            picker,
            text="只列出可再生成的缓存叶目录；不会包含 Cookie、密码、历史、书签、聊天记录或应用数据库。"
                 "选择后仍需指定另一块磁盘，并经过容量预检与逐文件校验。",
            wraplength=890
        ).pack(fill="x", padx=12, pady=10)
        box = tk.Listbox(picker, height=11)
        for item in candidates:
            box.insert("end", f"{item['application']}｜{item['category']}｜{item['path']}")
        box.pack(fill="both", expand=True, padx=12, pady=8)
        def choose():
            indexes = box.curselection()
            if len(indexes) != 1:
                self.messagebox.showwarning("请选择一个目录", "一次只能选择一个应用缓存目录。")
                return
            profile = candidates[indexes[0]]
            self.selected_migration_profile = profile
            self.migration_source_var.set(profile["path"])
            self.migration_plan = None
            self.stage_migration_button.configure(state="disabled")
            picker.destroy()
            self.migration_summary.set(
                f"已选择：{profile['application']}｜{profile['path']}。"
                "请再选择另一块磁盘的目标目录，然后生成迁移预检。"
            )
        ttk.Button(picker, text="使用所选缓存目录", command=choose).pack(pady=10)

    def _choose_migration_source(self):
        selected = self.filedialog.askdirectory(title="选择要迁移的具体数据/缓存目录")
        if selected:
            self.migration_source_var.set(selected)
            self.selected_migration_profile = None
            self.migration_plan = None
            self.stage_migration_button.configure(state="disabled")

    def _choose_migration_target(self):
        selected = self.filedialog.askdirectory(title="选择另一块磁盘上的目标父目录")
        if selected:
            self.migration_target_var.set(selected)
            self.migration_plan = None
            self.stage_migration_button.configure(state="disabled")

    def start_single_file_migration(self):
        selected = self.large_file_tree.selection()
        if not selected:
            self.messagebox.showinfo("请选择大文件", "请先在“大文件体检”列表中选择一个文件。")
            return
        try:
            row = self.large_file_rows[int(selected[0])]
            source = str(row["path"])
        except (ValueError, IndexError, KeyError):
            self.messagebox.showerror("无法读取文件", "所选文件记录无效，请重新扫描。")
            return
        target = self.filedialog.askdirectory(title="选择另一块磁盘上的目标目录")
        if not target:
            return
        if self.scanning:
            self.messagebox.showinfo("提示", "当前有任务正在运行，请稍后再试。")
            return
        try:
            plan = build_single_file_migration_plan(source, target)
        except Exception as exc:
            self.messagebox.showerror("迁移预检失败", str(exc))
            return
        if not plan["capacity_ok"]:
            self.messagebox.showwarning(
                "目标空间不足",
                f"文件大小：{format_bytes(plan['size_bytes'])}\\n"
                f"目标可用：{format_bytes(plan['target_free_bytes'])}\\n"
                f"含安全余量需要：{format_bytes(plan['required_free_bytes'])}"
            )
            return
        ok = self.messagebox.askyesno(
            "确认跨盘复制并校验",
            f"源文件：\\n{plan['source']}\\n\\n"
            f"目标文件：\\n{plan['target']}\\n\\n"
            f"文件大小：{format_bytes(plan['size_bytes'])}\\n"
            "将复制到另一块磁盘并进行 SHA-256 校验。不会覆盖目标已有文件，不会删除或修改源文件。"
            "复制完成后 C 盘空间仍不会释放，是否继续？"
        )
        if not ok:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在跨盘复制单个文件并校验 SHA-256；原文件保持不变……")
        threading.Thread(target=self._single_file_migration_worker, args=(plan,), daemon=True).start()

    def _single_file_migration_worker(self, plan):
        try:
            result = execute_single_file_staging_copy(plan, confirm=True)
            self.events.put(("single_file_migration_success", result))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_migration_plan(self):
        if self.scanning:
            self.messagebox.showinfo("提示", "当前有任务正在运行，请稍后再试。")
            return
        source = self.migration_source_var.get().strip()
        target = self.migration_target_var.get().strip()
        if not source or not target:
            self.messagebox.showwarning("缺少路径", "请先选择源目录和目标目录。")
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在检查迁移目录、文件清单和目标磁盘容量……")
        threading.Thread(target=self._migration_plan_worker, args=(source, target), daemon=True).start()

    def _migration_plan_worker(self, source, target):
        try:
            selected_profile = getattr(self, "selected_migration_profile", None)
            if selected_profile and Path(source).resolve() == Path(selected_profile["path"]).resolve():
                review = build_profile_cache_migration_review(selected_profile, target)
                plan = review["staging_plan"]
                plan["profile_cache_review"] = {
                    "schema": review["schema"],
                    "application": review["application"],
                    "category": review["category"],
                    "source": review["source"],
                    "application_health_required": True,
                    "source_delete_enabled": False,
                }
            else:
                plan = build_migration_plan(
                    source, target, require_different_volume=True
                )
            self.events.put(("migration_plan_success", plan))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_migration_stage(self):
        if self.scanning:
            return
        plan = self.migration_plan
        if not plan:
            self.messagebox.showwarning("没有迁移计划", "请先生成并检查迁移预检。")
            return
        if not plan.get("capacity_ok") or plan.get("rejected"):
            self.messagebox.showwarning("预检未通过", "目标容量不足或源目录存在未处理项目，暂不能复制。")
            return
        ok = self.messagebox.askyesno(
            "确认复制与校验",
            "将把源目录复制到目标磁盘并逐文件进行 SHA-256 校验。\n\n"
            "注意：这一步不会释放 C 盘空间，不会切换软件路径，也不会删除源数据。\n"
            "复制完成前请关闭正在写入该目录的应用。是否继续？"
        )
        if not ok:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在复制数据并逐文件校验 SHA-256；源目录保持不变……")
        threading.Thread(target=self._migration_stage_worker, args=(plan,), daemon=True).start()

    def _migration_stage_worker(self, plan):
        try:
            result = execute_staging_copy(plan, confirm=True)
            self.events.put(("migration_stage_success", result))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_migration_reverification(self):
        if self.scanning:
            return
        result = getattr(self, "staging_result", None)
        if not result:
            self.messagebox.showwarning("没有已验证副本", "请先完成跨盘复制与 SHA-256 校验。")
            return
        ok = self.messagebox.askyesno(
            "复核迁移副本",
            "将重新计算源目录和目标副本的文件清单及 SHA-256，并检查源目录是否仍被进程占用。\\n\\n"
            "此操作只读，不删除源文件、不切换路径。复核通过也仅表示可以进入下一步人工评估。是否继续？"
        )
        if not ok:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.verify_migration_button.configure(state="disabled")
        self.status.set("正在重新核对源目录与跨盘副本，并检查文件占用……")
        threading.Thread(target=self._migration_reverify_worker, args=(result,), daemon=True).start()

    def _migration_reverify_worker(self, result):
        try:
            report = verify_staged_copy_for_release(result)
            self.events.put(("migration_reverify_success", report))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_temp_cleanup(self):
        tk, ttk = self.tk, self.ttk
        if self.scanning:
            return
        roots = discover_temp_roots()
        choices = []
        for root_info in roots:
            try:
                preview = preview_stale_temp_files(root_info, min_age_days=7)
                if preview["file_count"] or preview["errors"]:
                    choices.append((root_info, preview))
            except (OSError, ValueError, RuntimeError):
                continue
        if not choices:
            self.messagebox.showinfo("没有发现可处理的过期临时文件",
                                     "未发现标准临时目录，或其中没有超过7天的普通文件。")
            return
        labels = [
            f"{p['label']}｜{format_bytes(v['logical_bytes'])}｜{v['file_count']:,} 个文件｜"
            f"{'需管理员权限' if v['requires_administrator'] else '当前用户权限'}"
            for p, v in choices
        ]
        picker = tk.Toplevel(self.root)
        picker.title("选择过期临时文件目录")
        picker.geometry("760x320")
        ttk.Label(picker, text="仅清理超过7天的普通文件；不删除目录、链接或近期文件。"
                  "系统临时目录需要管理员权限。", wraplength=700).pack(fill="x", padx=12, pady=10)
        box = tk.Listbox(picker, height=7)
        for label in labels:
            box.insert("end", label)
        box.pack(fill="both", expand=True, padx=12, pady=8)
        def proceed():
            selected = box.curselection()
            if not selected:
                self.messagebox.showwarning("未选择目录", "请选择一个临时目录。")
                return
            root_info, preview = choices[selected[0]]
            if preview["errors"] or preview["truncated"]:
                self.messagebox.showwarning("安全检查未通过",
                    "目录存在无法完整扫描的对象或达到扫描上限。本次不会清理。")
                return
            ok = self.messagebox.askyesno(
                "确认清理过期临时文件",
                f"目录：{preview['path']}\\n超过7天的文件：{preview['file_count']:,} 个\\n"
                f"逻辑大小：{format_bytes(preview['logical_bytes'])}\\n\\n"
                "只删除预览列出的普通文件，保留所有目录；文件可能被其他程序占用。"
                "此操作不可撤销，是否继续？"
            )
            if not ok:
                return
            picker.destroy()
            self.scanning = True
            self.scan_button.configure(state="disabled")
            self.temp_cleanup_button.configure(state="disabled")
            self.status.set("正在复核文件状态并清理过期临时文件……")
            threading.Thread(target=self._temp_cleanup_worker, args=(preview,), daemon=True).start()
        ttk.Button(picker, text="清理选中目录", command=proceed).pack(pady=10)

    def _temp_cleanup_worker(self, preview):
        try:
            result = clean_stale_temp_files(
                preview,
                confirmation=TEMP_CLEAN_CONFIRM_TOKEN,
                progress_callback=lambda payload: self.events.put(("temp_cleanup_progress", payload)),
            )
            self.events.put(("temp_cleanup_success", result))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_developer_cache_cleanup(self):
        if self.scanning:
            return
        discovered = discover_migration_profiles()
        choices = []
        profiles = [p for p in discovered.get("candidates", [])
                    if p.get("category") == "developer_package_cache"]
        # Include effective defaults discovered by the last read-only scan.
        app_by_tool = {"npm": "npm cache", "pip": "pip cache",
                       "pnpm": "pnpm store", "Yarn": "Yarn cache"}
        for row in (self.last_report or {}).get("developer_cache", {}).get("package_managers", []):
            raw = row.get("path")
            app = app_by_tool.get(row.get("tool"))
            if raw and app and not any(str(x.get("path", "")).casefold() == str(raw).casefold() for x in profiles):
                profiles.append({
                    "application": app, "category": "developer_package_cache",
                    "path": raw, "risk": "MEDIUM",
                    "notes": "由包管理器官方只读命令发现的有效缓存路径。",
                })
        for profile in profiles:
            try:
                preview = preview_developer_cache(profile)
                if preview["rejected_count"] == 0 and preview["file_count"] > 0:
                    choices.append((profile, preview))
            except (OSError, ValueError, RuntimeError):
                continue
        if not choices:
            self.messagebox.showinfo(
                "没有发现开发工具缓存",
                "未发现可访问的开发工具缓存。软件会优先查询 npm、pip、Yarn、pnpm 自身报告的缓存路径；不会猜测目录。"
            )
            return
        labels = [f"{p['application']}｜{format_bytes(v['logical_bytes'])}｜{p['path']}" for p,v in choices]
        picker = tk.Toplevel(self.root)
        picker.title("选择开发工具缓存")
        picker.geometry("900x340")
        ttk.Label(picker,text="将调用对应包管理器官方清理命令，不直接删除目录。请先停止构建、安装和下载任务。",wraplength=850).pack(fill="x",padx=12,pady=10)
        box=tk.Listbox(picker,height=9)
        for label in labels: box.insert("end",label)
        box.pack(fill="both",expand=True,padx=12,pady=8)
        def proceed():
            selected=box.curselection()
            if not selected:
                self.messagebox.showwarning("未选择缓存","请选择一个开发工具缓存。"); return
            profile,preview=choices[selected[0]]
            ok=self.messagebox.askyesno("确认清理开发工具缓存",
                f"工具：{preview['application']}\\n目录：{preview['path']}\\n逻辑大小：{format_bytes(preview['logical_bytes'])}\\n执行命令：{' '.join(preview['command'])}\\n\\n"
                "后续构建可能需要重新下载依赖。此操作不可撤销，是否继续？")
            if not ok: return
            picker.destroy()
            self.scanning=True
            self.scan_button.configure(state="disabled")
            self.developer_cache_button.configure(state="disabled")
            self.status.set("正在调用包管理器官方缓存清理命令……")
            threading.Thread(target=self._developer_cache_worker,args=(profile,),daemon=True).start()
        ttk.Button(picker,text="执行官方缓存清理",command=proceed).pack(pady=10)

    def _developer_cache_worker(self,profile):
        try:
            result=clean_developer_cache(profile,confirmation=DEVELOPER_CACHE_CONFIRM_TOKEN)
            self.events.put(("developer_cache_success",result))
        except Exception as exc:
            self.events.put(("error",repr(exc)))

    def start_safe_cache_cleanup(self):
        if self.scanning:
            return
        discovered = discover_migration_profiles()
        profiles = discovered.get("candidates", [])
        choices = []
        for profile in profiles:
            try:
                preview = preview_discovered_cache(profile)
                if preview["file_count"] > 0 and preview["rejected_count"] == 0:
                    choices.append((profile, preview))
            except (OSError, ValueError, RuntimeError):
                continue
        if not choices:
            self.messagebox.showinfo(
                "没有可处理的已识别缓存",
                "当前没有发现符合安全规则的浏览器或 Adobe 缓存目录。"
            )
            return
        # Keep the UI compact: let the user select one exact discovered path.
        labels = [
            f"{p['application']}｜{format_bytes(v['logical_bytes'])}｜{p['path']}"
            for p, v in choices
        ]
        picker = tk.Toplevel(self.root)
        picker.title("选择要清理的已识别缓存")
        picker.geometry("900x360")
        ttk.Label(
            picker, text="只列出已识别的浏览器/Adobe 缓存目录。请先关闭对应应用。",
            wraplength=850
        ).pack(fill="x", padx=12, pady=10)
        box = tk.Listbox(picker, height=10)
        for label in labels:
            box.insert("end", label)
        box.pack(fill="both", expand=True, padx=12, pady=8)
        def proceed():
            selected = box.curselection()
            if not selected:
                self.messagebox.showwarning("未选择缓存", "请选择一个缓存目录。")
                return
            profile, preview = choices[selected[0]]
            ok = self.messagebox.askyesno(
                "确认清理缓存",
                f"应用：{preview['application']}\\n"
                f"目录：{preview['path']}\\n"
                f"文件：{preview['file_count']:,} 个\\n"
                f"逻辑大小：{format_bytes(preview['logical_bytes'])}\\n\\n"
                "将只删除该缓存目录内可安全枚举的内容，保留缓存目录本身。"
                "对应应用必须已完全退出。此操作不可撤销，是否继续？"
            )
            if not ok:
                return
            picker.destroy()
            self.scanning = True
            self.scan_button.configure(state="disabled")
            self.cache_cleanup_button.configure(state="disabled")
            self.status.set("正在复核应用进程并清理选定缓存……")
            threading.Thread(
                target=self._safe_cache_cleanup_worker,
                args=(profile,), daemon=True
            ).start()
        ttk.Button(picker, text="清理选中缓存", command=proceed).pack(pady=10)

    def _safe_cache_cleanup_worker(self, profile):
        try:
            result = clean_discovered_cache(profile, confirmation=CONFIRM_TOKEN)
            self.events.put(("cache_cleanup_success", result))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_browser_health_check(self):
        if self.scanning:
            return
        result = getattr(self, "staging_result", None)
        if not result:
            self.messagebox.showwarning("缺少已验证副本", "请先完成迁移复制与 SHA-256 校验。")
            return
        executable = self.filedialog.askopenfilename(
            title="选择 Chrome 或 Microsoft Edge 程序",
            filetypes=[("浏览器程序", "*.exe")]
        )
        if not executable:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.browser_health_button.configure(state="disabled")
        self.status.set("正在使用临时配置启动浏览器并检查暂存目标路径……")
        threading.Thread(
            target=self._browser_health_worker, args=(result, executable), daemon=True
        ).start()

    def _browser_health_worker(self, result, executable):
        try:
            report = run_chromium_isolated_cache_smoke(result, executable)
            self.events.put(("application_health_success", report))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def choose_cache_recovery_journal(self):
        selected = self.filedialog.askopenfilename(
            title="选择清理事务日志（cache-cleanup-journal.json）",
            filetypes=[("缓存清理事务日志", "cache-cleanup-journal.json"),
                       ("JSON 文件", "*.json"), ("所有文件", "*.*")]
        )
        if selected:
            self.cache_recovery_journal = selected
            self.cache_recovery_plan = None
            self.cache_recovery_journal_var.set(selected)
            self.cache_recovery_preview_button.configure(state="normal")
            self.cache_recovery_execute_button.configure(state="disabled")
            self.migration_summary.set("已选择事务日志。请先检查跨卷备份完整性；预检不会修改任何文件。")

    def start_cache_recovery_preview(self):
        if self.scanning:
            self.messagebox.showinfo("提示", "当前有任务正在运行，请稍后再试。")
            return
        if not self.cache_recovery_journal:
            self.messagebox.showwarning("缺少事务日志", "请先选择 cache-cleanup-journal.json。")
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.cache_recovery_preview_button.configure(state="disabled")
        self.status.set("正在核对事务日志、备份文件 SHA-256 和原位置冲突；只读检查中……")
        threading.Thread(target=self._cache_recovery_preview_worker,
                         args=(self.cache_recovery_journal,), daemon=True).start()

    def _cache_recovery_preview_worker(self, journal_path):
        try:
            plan = build_cache_interruption_recovery_plan(journal_path)
            self.events.put(("cache_recovery_preview_success", plan))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_cache_recovery_execute(self):
        if self.scanning:
            self.messagebox.showinfo("提示", "当前有任务正在运行，请稍后再试。")
            return
        plan = self.cache_recovery_plan
        if not plan or plan.get("ready_for_recovery") is not True:
            self.messagebox.showwarning("恢复条件不满足", "请先生成通过的恢复预检；存在冲突或备份异常时不能恢复。")
            return
        missing = plan.get("missing_files", [])
        if not missing:
            self.messagebox.showinfo("无需恢复", "原位置文件已完整存在，没有需要恢复的缺失文件。")
            return
        ok = self.messagebox.askyesno(
            "确认恢复缺失文件",
            f"将从已验证的跨盘备份恢复 {len(missing):,} 个缺失文件，合计 "
            f"{format_bytes(plan.get('recovery_bytes', 0))}。\\n\\n"
            "不会覆盖原位置已有文件，不会删除或修改备份。恢复后逐文件复核 SHA-256。是否继续？"
        )
        if not ok:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.cache_recovery_execute_button.configure(state="disabled")
        self.status.set("正在恢复缺失文件并复核 SHA-256；备份保持不变……")
        threading.Thread(target=self._cache_recovery_execute_worker,
                         args=(plan,), daemon=True).start()

    def _cache_recovery_execute_worker(self, plan):
        try:
            result = execute_cache_interruption_recovery(plan, confirm=True)
            self.events.put(("cache_recovery_execute_success", result))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_source_release_review(self):
        if not getattr(self, "reverification_report", None):
            self.messagebox.showwarning("缺少复核报告", "请先完成迁移副本二次复核。")
            return
        health_path = self.filedialog.askopenfilename(
            title="选择应用健康检查 JSON 报告",
            filetypes=[("JSON 报告", "*.json"), ("所有文件", "*.*")]
        )
        if not health_path:
            return
        restore_path = self.filedialog.askopenfilename(
            title="选择独立恢复演练 JSON 报告",
            filetypes=[("JSON 报告", "*.json"), ("所有文件", "*.*")]
        )
        if not restore_path:
            return
        try:
            with open(health_path, "r", encoding="utf-8") as stream:
                health = json.load(stream)
            with open(restore_path, "r", encoding="utf-8") as stream:
                restore = json.load(stream)
            report = build_source_release_review(
                self.reverification_report, health, restore, reviewed_by_user=False
            )
        except Exception as exc:
            self.messagebox.showerror("报告读取失败", repr(exc))
            return
        self.migration_details.delete("1.0", "end")
        self.migration_details.insert("1.0", json.dumps(report, ensure_ascii=False, indent=2))
        self.migration_summary.set(
            f"释放审查：{report['status']}；阻断项 {len(report['blockers'])}。"
            "本功能不会删除源文件或切换路径。"
        )
        self.status.set("已生成源数据释放审查报告；未执行删除或路径切换。")
        self._last_release_review = report

    def start_software_residue_scan(self):
        if self.scanning:
            self.messagebox.showinfo("提示", "当前有任务正在运行，请稍后再扫描。")
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.status.set("正在只读检查软件安装目录与卸载注册信息；不会删除或修改任何内容。")
        threading.Thread(target=self._software_residue_worker, daemon=True).start()

    def _software_residue_worker(self):
        try:
            report = build_software_residue_report()
            self.events.put(("software_residue_success", report))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_duplicate_scan(self):
        if self.scanning:
            self.messagebox.showinfo("提示", "当前正在分析，请稍后再启动查重。")
            return
        selected = self.filedialog.askdirectory(title="选择要查找重复大文件的目录")
        if not selected:
            return
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.status.set(f"正在对所选目录查找完全重复文件：{selected}")
        threading.Thread(
            target=self._duplicate_worker, args=(selected,), daemon=True
        ).start()

    def _duplicate_worker(self, selected):
        try:
            report = find_exact_duplicates([selected])
            self.events.put(("duplicate_success", report))
        except Exception as exc:
            self.events.put(("error", repr(exc)))

    def start_duplicate_keeper_review(self):
        report = getattr(self, "duplicate_report", None)
        selected = self.duplicate_tree.selection()
        if not report or not selected:
            self.messagebox.showinfo("请选择重复组", "请先查重，再选择一组完全重复文件。")
            return
        try:
            group_index = int(selected[0])
            group = report["duplicate_groups"][group_index]
        except (ValueError, IndexError, KeyError):
            self.messagebox.showerror("无法生成方案", "所选重复组无效。")
            return
        if report.get("truncated"):
            self.messagebox.showwarning("报告不完整", "查重报告存在截断，需重新完成查重后再生成方案。")
            return
        files = group.get("files", [])
        picker = tk.Toplevel(self.root)
        picker.title("选择要保留的文件")
        picker.geometry("900x360")
        ttk.Label(
            picker,
            text="请选择唯一保留版本。软件会重新核对每个文件的 SHA-256；本步骤只生成复核清单，不会删除或移动文件。",
            wraplength=850
        ).pack(fill="x", padx=12, pady=10)
        box = tk.Listbox(picker, height=10)
        for row in files:
            box.insert("end", f"{format_bytes(row.get('size_bytes'))}｜{row.get('path')}")
        box.pack(fill="both", expand=True, padx=12, pady=8)
        box.selection_set(0)
        def proceed():
            indexes = box.curselection()
            if len(indexes) != 1:
                self.messagebox.showwarning("选择保留版本", "请选择一个且仅一个保留文件。")
                return
            try:
                plan = build_duplicate_keeper_review(report, group_index, indexes[0])
            except Exception as exc:
                self.messagebox.showerror("复核失败", str(exc))
                return
            output = Path.cwd() / f"cdrive-master-duplicate-review-{group_index + 1}.json"
            output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
            picker.destroy()
            self.duplicate_detail.set(
                f"保留版本：{plan['keeper']['path']}\\n"
                f"内容 SHA-256 已重新核验；候选副本：{len(plan['review_candidates'])}；"
                f"排除项：{len(plan['excluded_candidates'])}；"
                f"候选逻辑大小：{format_bytes(plan['review_candidate_logical_bytes'])}。\\n"
                f"复核清单：{output}\\n"
                "注意：未删除、未移动任何文件，删除授权仍为关闭。"
            )
            self.status.set(f"重复文件保留复核清单已生成：{output}")
        ttk.Button(picker, text="核验并生成复核清单", command=proceed).pack(pady=10)

    def _show_duplicate_detail(self, _event=None):
        selected = self.duplicate_tree.selection()
        if not selected or not getattr(self, "duplicate_report", None):
            return
        try:
            row = self.duplicate_report.get("duplicate_groups", [])[int(selected[0])]
        except (ValueError, IndexError):
            return
        paths = "\\n".join(x["path"] for x in row["files"])
        self.duplicate_detail.set(
            f"SHA-256：{row['sha256']}\\n"
            f"副本数：{row['file_count']}；单份大小：{format_bytes(row['size_each_bytes'])}；"
            f"理论可回收上限：{format_bytes(row['theoretical_reclaim_upper_bytes'])}\\n"
            f"{paths}\\n"
            "注意：完全重复不代表可以自动删除；请人工确认版本、来源、备份和使用情况。"
        )

    def _show_dev_cache_detail(self, _event=None):
        selected = self.dev_cache_tree.selection()
        if not selected or not self.last_report:
            return
        try:
            row = self.last_report.get("developer_cache", {}).get("package_managers", [])[int(selected[0])]
        except (ValueError, IndexError):
            return
        measured = row.get("measurement") or {}
        self.dev_cache_detail.set(
            f"{row.get('tool')}：{row.get('path') or '未定位'}；状态：{row.get('path_state')}。\\n"
            f"文件：{measured.get('files', 0):,}；目录：{measured.get('directories', 0):,}；"
            f"逻辑占用：{format_bytes(measured.get('logical_bytes'))}。\\n"
            f"注意：{row.get('warning')}"
        )

    def _show_app_cache_detail(self, _event=None):
        selected = self.app_cache_tree.selection()
        if not selected or not self.last_report:
            return
        try:
            row = self.last_report.get("application_cache", {}).get("applications", [])[int(selected[0])]
        except (ValueError, IndexError):
            return
        self.app_cache_detail.set(
            f"{row.get('application')}：{format_bytes(row.get('candidate_logical_bytes'))}，"
            f"{row.get('candidate_files')} 个候选文件；进程状态：{row.get('process_state')}。\n"
            f"建议：{row.get('recommended_action')}\n"
            f"注意：{row.get('warning')}"
        )

    def _show_large_file_detail(self, _event=None):
        selected = self.large_file_tree.selection()
        if not selected:
            return
        try:
            row = self.large_file_rows[int(selected[0])]
        except (ValueError, IndexError):
            return
        self.large_file_detail.set(
            f"{row.get('name', '')}｜{format_bytes(row.get('size_bytes'))}\\n"
            f"路径：{row.get('path', '')}\\n"
            f"用途初筛：{row.get('group', '')}；风险：{row.get('risk', '未知')}\\n"
            f"修改时间：{row.get('modified_at') or '未知'}；距今：{row.get('age_days') if row.get('age_days') is not None else '未知'} 天\\n"
            f"建议：{row.get('action', '')}\\n"
            "执行权限：无。必须由用户确认文件内容、来源和备份后再决定；本页不会删除或迁移。"
        )

    def _show_opportunity_detail(self, _event=None):
        selected = self.opportunity_tree.selection()
        if not selected:
            return
        try:
            row = self.opportunity_rows[int(selected[0])]
        except (ValueError, IndexError):
            return
        self.opportunity_detail.set(
            f"{row.get('title', '')}\n"
            f"路径/来源：{row.get('source', '')}\n"
            f"证据：{row.get('evidence', '')}\n"
            f"建议：{row.get('action', '')}\n"
            f"下一步：{row.get('next_step', '人工复核后再决定。')}\n"
            f"风险：{row.get('risk', '未知')}；置信度：{row.get('confidence', '未知')}\n"
            f"注意：{row.get('warning', '')}\n"
            "执行授权：无；当前只提供人工复核建议。"
        )

    def capture_baseline(self):
        """Persist a point-in-time volume snapshot for later comparison."""
        try:
            snapshot = capture_space_snapshot("C:/", label="manual-baseline")
            saved = save_space_snapshot(snapshot, self.history_path)
            self.status.set(
                f"已记录 C 盘空间基线：可用 {format_bytes(snapshot['free_bytes'])}；"
                f"历史记录共 {saved['history_count']} 条。"
            )
            self.messagebox.showinfo(
                "空间基线已记录",
                f"C 盘当前可用空间：{format_bytes(snapshot['free_bytes'])}\\n"
                "这只是时间点快照，不代表清理收益。"
            )
        except Exception as exc:
            self.messagebox.showerror("记录空间基线失败", repr(exc))

    def compare_baseline(self):
        """Compare the latest two C: volume snapshots without attributing changes."""
        try:
            comparison = compare_history(self.history_path, root="C:/")
            observed = comparison.get("observed_net_free_space_gain_bytes")
            if observed is None:
                observed = comparison.get("free_space_delta_bytes", 0)
            self.status.set(
                "空间变化对比完成："
                f"可用空间净变化 {format_bytes(observed)}。"
                "该变化不能单独归因于某项清理操作。"
            )
            self.messagebox.showinfo(
                "空间变化对比",
                f"前后可用空间净变化：{format_bytes(observed)}\\n"
                "正数表示增加，负数表示减少。\\n"
                "注意：这是两个时间点之间的卷级变化，不能单独证明由某项清理操作造成。"
            )
        except Exception as exc:
            self.messagebox.showerror("空间变化对比失败", str(exc))

    def refresh_cleanup_history(self):
        """Reload and filter the read-only cleanup ledger."""
        try:
            view = build_history_view(limit=500)
            rows = filter_history_events(
                view.get("display_events", []),
                query=self.cleanup_history_query.get(),
                status=self.cleanup_history_status.get(),
                date_from=self.cleanup_history_from.get(),
                date_to=self.cleanup_history_to.get(),
            )
        except (OSError, ValueError, TypeError) as exc:
            self.cleanup_history_summary.set(f"读取/筛选清理历史失败：{exc}")
            return
        self._cleanup_history_all_rows = rows
        self._cleanup_history_rows = {}
        for item in self.cleanup_history_tree.get_children():
            self.cleanup_history_tree.delete(item)
        for index, row in enumerate(rows):
            event_id = str(row.get("event_id") or f"event-{index}")
            iid = f"cleanup-history-{index}"
            self._cleanup_history_rows[iid] = row
            measured = row.get("measured_delta_bytes")
            self.cleanup_history_tree.insert(
                "", "end", iid=iid,
                values=(
                    str(row.get("recorded_at") or "")[:19].replace("T", " "),
                    row.get("action", "维护操作"),
                    row.get("status", "UNKNOWN"),
                    format_bytes(row.get("logical_bytes")),
                    format_bytes(measured) if measured is not None else "未测量",
                )
            )
        summary = view.get("summary") or {}
        self.cleanup_history_summary.set(
            f"显示 {len(rows)} / 最近 {view.get('returned_count', 0)} 笔"
            f"（账本共 {view.get('total_count', 0)} 笔）｜"
            f"各卷已归属净变化：{' / '.join(f'{drive} {format_bytes(delta)}' for drive, delta in summary.get('successful_net_free_delta_by_volume', {}).items()) or '无'}｜"
            f"已测量 {summary.get('measured_event_count', 0)} 笔｜"
            f"未测量 {summary.get('unmeasured_event_count', 0)} 笔｜"
            f"失败 {summary.get('failed_event_count', 0)} 笔。"
            "未归属的历史测量不计入各卷；累计不代表当前空间或纯清理收益。"
        )
        if not rows:
            self.cleanup_history_detail.delete("1.0", "end")
            self.cleanup_history_detail.insert("end", "没有符合当前筛选条件的清理记录。")

    def show_cleanup_history_detail(self, _event=None):
        selected = self.cleanup_history_tree.selection()
        if not selected:
            return
        row = self._cleanup_history_rows.get(selected[0])
        if not row:
            return
        lines = [
            f"时间：{row.get('recorded_at')}",
            f"操作：{row.get('action')}",
            f"状态：{row.get('status')}",
            f"事务编号：{row.get('event_id')}",
            f"逻辑删除量：{format_bytes(row.get('logical_bytes'))}",
            f"源卷实测净变化（{row.get('measured_volume') or '未知卷'}）：{format_bytes(row.get('measured_delta_bytes'))}",
            f"备份卷实测净变化（{row.get('backup_measured_volume') or '未知卷'}）：{format_bytes(row.get('backup_measured_delta_bytes'))}",
            f"来源：{row.get('source') or '未记录'}",
            f"备份目录：{row.get('backup_directory') or '无'}",
            f"备份校验：{row.get('backup_verified')}",
            f"回滚未完成：{row.get('rollback_incomplete')}",
            f"错误：{row.get('error') or '无'}",
            "",
            row.get("notice") or "历史账本记录；卷级净变化可能受同期系统活动影响。",
        ]
        self.cleanup_history_detail.delete("1.0", "end")
        self.cleanup_history_detail.insert("end", "\\n".join(lines))

    def export_cleanup_history(self):
        rows = getattr(self, "_cleanup_history_all_rows", [])
        if not rows:
            self.messagebox.showinfo("没有可导出的记录", "请先刷新历史，或调整筛选条件。")
            return
        path = self.filedialog.asksaveasfilename(
            title="导出当前筛选的清理历史",
            defaultextension=".json",
            initialfile="CDriveMaster-Cleanup-History.json",
            filetypes=[("JSON 报告", "*.json")]
        )
        if not path:
            return
        payload = {
            "schema": "cdrivemaster.cleanup-history-export.v1",
            "exported_rows": len(rows),
            "events": rows,
            "notice": "仅导出当前筛选结果；卷级净变化可能受同期系统活动影响。",
        }
        try:
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        except OSError as exc:
            self.messagebox.showerror("导出失败", f"无法保存清理历史：{exc}")
            return
        self.status.set(f"清理历史已导出：{path}")

    def refresh_system_change_history(self):
        """Refresh the read-only system-change journal view."""
        records = list_system_change_records(limit=500)
        self._system_history_records = {}
        for item in self.system_history_tree.get_children():
            self.system_history_tree.delete(item)
        for record in records:
            record_id = str(record.get("record_id", "unknown"))
            self._system_history_records[record_id] = record
            before = record.get("before") or {}
            timestamp = record.get("updated_at") or before.get("captured_at") or "时间未知"
            integrity = (record.get("_integrity") or {}).get("status", "UNKNOWN")
            self.system_history_tree.insert(
                "", "end", iid=record_id,
                values=(timestamp, record.get("operation", "未知"),
                        record.get("status", "未知"), integrity)
            )
        self.system_history_summary.set(
            f"共读取 {len(records)} 条记录。完整性摘要仅用于发现意外损坏，不是防篡改签名；旧版无摘要记录会标记为旧版未封存。"
        )
        if not records:
            self.system_history_detail.delete("1.0", "end")
            self.system_history_detail.insert("end", "尚无系统级操作记录。执行过受支持的系统治理操作后，记录会显示在这里。")

    def show_system_change_history_detail(self, _event=None):
        selected = self.system_history_tree.selection()
        if not selected:
            return
        record = self._system_history_records.get(selected[0])
        if not record:
            return
        before = record.get("before") or {}
        after = record.get("after") or {}
        details = record.get("details") or {}
        operation = record.get("operation", "")
        status = record.get("status", "")
        assessment = build_recovery_assessment(record)
        integrity = record.get("_integrity") or {}
        content = [
            f"操作：{operation}",
            f"状态：{status}（阶段：{record.get('phase', '未知')}）",
            f"记录编号：{record.get('record_id', '未知')}",
            f"记录文件：{record.get('_source_path', '未知')}",
            f"完整性：{integrity.get('status', 'UNKNOWN')} — {integrity.get('notice', '')}",
            "",
            "操作前状态：",
            json.dumps(before, ensure_ascii=False, indent=2, default=str),
            "",
            "操作后状态：",
            json.dumps(after, ensure_ascii=False, indent=2, default=str),
            "",
            "附加信息：",
            json.dumps(details, ensure_ascii=False, indent=2, default=str),
            "",
            "",
            f"恢复评估：{assessment.get('headline')}",
            f"风险级别：{assessment.get('level')}",
            "建议步骤：",
            *[f"{index}. {step}" for index, step in enumerate(assessment.get("steps", []), 1)],
            "",
            assessment.get("notice", ""),
        ]
        self.system_history_detail.delete("1.0", "end")
        self.system_history_detail.insert("end", "\n".join(content))

    def open_cleaner_center(self, design=False):
        from .cleaner_center import CacheCleanupCenter
        center = getattr(self, "_cache_center", None)
        if center is not None and center.window.winfo_exists():
            center.window.deiconify()
            center.window.lift()
            if not center.busy and design != getattr(center, "design", False):
                center.scan(design=design)
            return
        self._cache_center = CacheCleanupCenter(self.root)
        self._cache_center.scan(design=True) if design else self._cache_center.scan()

    def _set_quarantine_details(self, text: str):
        widget = getattr(self, "quarantine_details", None)
        if widget is None:
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def select_quarantine_manifest(self):
        path = self.filedialog.askopenfilename(
            title="选择隔离批次 manifest.json",
            filetypes=[("隔离批次清单", "manifest.json"), ("JSON 文件", "*.json")]
        )
        if not path:
            return
        self.quarantine_manifest_path = Path(path)
        self.quarantine_expiry_plan = None
        self.quarantine_manifest_var.set(f"当前批次：{path}")
        self.quarantine_plan_var.set("尚未检查到期资格。")
        self._set_quarantine_details(
            "已选择隔离批次。点击“检查到期资格”进行只读核验；此操作不会删除或移动文件。"
        )

    def preview_quarantine_expiry(self):
        manifest = getattr(self, "quarantine_manifest_path", None)
        if not manifest:
            self.messagebox.showinfo("请先选择批次", "请先选择隔离批次目录中的 manifest.json。")
            return
        try:
            plan = build_quarantine_expiry_plan(manifest, retention_days=30)
            self.quarantine_expiry_plan = plan
            self.quarantine_plan_var.set(
                f"批次 {plan.get('batch_id')}｜已隔离 {plan.get('batch_age_days')} 天｜"
                f"可清理 {plan.get('eligible_count')} 个文件（逻辑大小 {format_bytes(plan.get('eligible_bytes', 0))}）｜"
                f"阻止 {plan.get('blocked_count')} 个文件"
            )
            lines = [
                "到期资格检查（只读）",
                f"批次编号：{plan.get('batch_id')}",
                f"隔离天数：{plan.get('batch_age_days')}",
                f"保留期：{plan.get('retention_days')} 天",
                f"符合条件：{plan.get('eligible_count')} 个，{format_bytes(plan.get('eligible_bytes', 0))}",
                f"被阻止：{plan.get('blocked_count')} 个",
                "",
                "【可清理候选】",
            ]
            lines.extend(
                f"✓ {row.get('path')}｜{format_bytes(row.get('size_bytes', 0))}"
                for row in plan.get("eligible", [])
            )
            lines.extend(["", "【被阻止项目】"])
            lines.extend(
                f"× {row.get('path')}｜{row.get('reason')}"
                for row in plan.get("blocked", [])
            )
            lines.extend(["", plan.get("notice", "")])
            if plan.get("eligible_count"):
                lines.extend([
                    "",
                    "本批次永久清理确认短语：",
                    plan.get("confirmation_phrase", ""),
                    "只有逐字输入该短语才会执行永久删除。"
                ])
            self._set_quarantine_details("\\n".join(lines))
            self.status.set("隔离批次到期资格检查完成；本次仅检查，没有删除文件。")
        except Exception as exc:
            self.quarantine_expiry_plan = None
            self.messagebox.showerror("批次检查失败", str(exc))

    def restore_quarantine_batch(self):
        manifest = getattr(self, "quarantine_manifest_path", None)
        if not manifest:
            self.messagebox.showinfo("请先选择批次", "请先选择隔离批次目录中的 manifest.json。")
            return
        ok = self.messagebox.askyesno(
            "恢复隔离批次",
            "将尝试把本批次仍存在的隔离文件恢复到原位置。\\n"
            "原位置已有同名文件、哈希不匹配或路径异常的文件会被跳过，不会覆盖现有文件。\\n\\n是否继续？"
        )
        if not ok:
            return
        try:
            result = restore_stale_temp_quarantine(
                manifest, confirmation="RESTORE_STALE_TEMP_FILES"
            )
            self._set_quarantine_details(json.dumps(result, ensure_ascii=False, indent=2))
            self.quarantine_expiry_plan = None
            self.status.set(
                f"隔离批次恢复结束：成功 {result.get('restored_file_count', 0)} 个，"
                f"冲突 {len(result.get('conflicts', []))} 个，失败 {len(result.get('failures', []))} 个。"
            )
            self.messagebox.showinfo("恢复操作完成", self.status.get())
        except Exception as exc:
            self.messagebox.showerror("恢复失败", str(exc))

    def delete_expired_quarantine_batch(self):
        manifest = getattr(self, "quarantine_manifest_path", None)
        plan = getattr(self, "quarantine_expiry_plan", None)
        if not manifest or not plan:
            self.messagebox.showinfo("请先检查批次", "请先选择批次并检查到期资格。")
            return
        if not plan.get("eligible_count"):
            self.messagebox.showwarning("没有可清理文件", "本批次没有满足保留期和完整性要求的文件。")
            return
        from tkinter import simpledialog
        phrase = plan.get("confirmation_phrase", "")
        ok = self.messagebox.askyesno(
            "永久删除确认",
            f"即将永久删除 {plan['eligible_count']} 个已到期文件。\\n"
            f"文件逻辑大小：{format_bytes(plan.get('eligible_bytes', 0))}\\n"
            "此操作不可撤销。请确认这些文件不再需要。\\n\\n是否继续输入批次确认短语？"
        )
        if not ok:
            return
        entered = simpledialog.askstring(
            "输入批次专属确认短语",
            f"请逐字输入以下短语以永久删除：\\n\\n{phrase}",
            parent=self.root
        )
        if entered != phrase:
            self.messagebox.showwarning("确认不匹配", "确认短语不匹配；没有执行永久删除。")
            return
        try:
            # Measure the source volume, which is where the original Temp files lived.
            # Quarantine uses same-volume moves, so this is the volume whose free space
            # should change after permanent deletion.
            try:
                manifest_data = json.loads(Path(manifest).read_text(encoding="utf-8"))
                measurement_path = manifest_data.get("source_root") or str(Path(manifest).parent)
            except Exception:
                measurement_path = str(Path(manifest).parent)
            before_space = capture_volume_snapshot(measurement_path)
            result = permanently_delete_expired_quarantine(
                manifest, confirmation=entered, retention_days=30
            )
            after_space = capture_volume_snapshot(measurement_path)
            result["volume_space_measurement"] = compare_volume_snapshots(before_space, after_space)
            self.quarantine_expiry_plan = None
            self._set_quarantine_details(json.dumps(result, ensure_ascii=False, indent=2))
            measurement = result["volume_space_measurement"]
            delta = measurement.get("verified_free_space_delta_bytes")
            if measurement.get("status") == "MEASURED":
                measured_text = (
                    f"卷可用空间净变化：{format_bytes(delta)}"
                    if delta >= 0 else f"卷可用空间减少：{format_bytes(abs(delta))}"
                )
            else:
                measured_text = "卷可用空间变化：未能核实"
            self.status.set(
                f"到期清理完成：删除 {result.get('deleted_file_count', 0)} 个文件，"
                f"逻辑删除量 {format_bytes(result.get('deleted_logical_bytes', 0))}；"
                f"{measured_text}。该变化还可能受其他系统活动影响。"
            )
            self.messagebox.showinfo("到期清理结果", self.status.get())
        except Exception as exc:
            self.messagebox.showerror("永久清理失败", str(exc))

    def _render_cleanup_task_center(self, task_center: dict):
        """Render the read-only unified cleanup queue."""
        tree = getattr(self, "cleanup_task_tree", None)
        if tree is None:
            return
        self._cleanup_task_rows = {}
        for item in tree.get_children():
            tree.delete(item)
        for task in task_center.get("tasks", []):
            task_id = str(task.get("task_id"))
            self._cleanup_task_rows[task_id] = task
            candidate = task.get("candidate_upper_bound_bytes")
            tree.insert(
                "", "end", iid=task_id, text=task.get("title", "未命名项目"),
                values=(
                    task.get("category", "MANUAL_REVIEW"),
                    task.get("risk", "未知"),
                    task.get("task_status", "WAITING_REVIEW"),
                    format_bytes(candidate) if candidate is not None else "未知",
                )
            )
        self.cleanup_task_summary.set(
            f"共 {task_center.get('task_count', 0)} 项｜"
            f"待复核 {task_center.get('waiting_review_count', 0)} 项｜"
            f"范围冲突 {task_center.get('overlapping_scope_task_count', 0)} 项｜"
            f"阻断 {task_center.get('blocked_count', 0)} 项｜"
            "不提供自动执行授权"
        )
        if not task_center.get("tasks"):
            self.cleanup_task_detail.delete("1.0", "end")
            self.cleanup_task_detail.insert("end", "当前没有清理候选。请先完成全面体检。")

    def show_cleanup_task_detail(self, _event=None):
        selected = self.cleanup_task_tree.selection()
        if not selected:
            return
        task = self._cleanup_task_rows.get(selected[0])
        if not task:
            return
        lines = [
            f"项目：{task.get('title')}",
            f"任务编号：{task.get('task_id')}",
            f"类型：{task.get('category')}",
            f"风险：{task.get('risk')}",
            f"当前状态：{task.get('task_status')}",
            f"候选上限：{format_bytes(task.get('candidate_upper_bound_bytes'))}",
            f"来源范围：{task.get('source') or '未提供'}",
            "",
            "阻断/复核原因：",
        ]
        lines.extend(
            f"• {reason}" for reason in (task.get("blockers") or ["当前没有额外阻断说明。"])
        )
        conflicts = task.get("scope_conflict_with") or []
        lines.extend(["", f"范围冲突任务：{', '.join(conflicts) if conflicts else '未发现'}"])
        history = task.get("matched_history_event_ids") or []
        lines.extend([
            f"关联历史事件：{', '.join(history) if history else '无'}",
            "",
            "安全说明：此任务尚未获得执行授权；候选大小不是实际释放量。"
        ])
        self.cleanup_task_detail.delete("1.0", "end")
        self.cleanup_task_detail.insert("end", "\n".join(lines))

    def export_latest_cleanup_run_report(self):
        report = getattr(self, "last_cleanup_run_report", None)
        if not report:
            self.messagebox.showinfo("暂无清理报告", "完成一次支持的清理操作后，即可导出本次清理报告。")
            return
        path = self.filedialog.asksaveasfilename(
            title="导出清理结果报告",
            defaultextension=".json",
            initialfile="CDriveMaster-Cleanup-Run-Report.json",
            filetypes=[("JSON 报告", "*.json")]
        )
        if not path:
            return
        try:
            Path(path).write_text(
                json.dumps(report, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8"
            )
        except OSError as exc:
            self.messagebox.showerror("导出失败", f"无法保存清理报告：{exc}")
            return
        self.status.set(f"清理结果报告已导出：{path}")

    def save_cleanup_task_center_copy(self):
        task_center = getattr(self, "cleanup_task_center", None)
        if not task_center:
            self.messagebox.showinfo("尚无任务清单", "请先完成一次全面体检。")
            return
        path = self.filedialog.asksaveasfilename(
            title="导出清理任务清单",
            defaultextension=".json",
            initialfile="cdrive-master-cleanup-task-center.json",
            filetypes=[("JSON 清单", "*.json")]
        )
        if not path:
            return
        try:
            Path(path).write_text(
                json.dumps(task_center, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except OSError as exc:
            self.messagebox.showerror("导出失败", f"无法保存任务清单：{exc}")
            return
        self.status.set(f"清理任务清单已导出：{path}；该清单不包含执行授权。")

    def save_action_plan_copy(self):
        if not self.action_plan:
            self.messagebox.showinfo("尚无瘦身计划", "请先完成一次全面分析或打开分析报告。")
            return
        path = self.filedialog.asksaveasfilename(
            title="导出一键瘦身计划",
            defaultextension=".json",
            initialfile="cdrive-master-one-click-slimming-plan.json",
            filetypes=[("JSON 计划", "*.json")]
        )
        if path:
            Path(path).write_text(
                json.dumps(self.action_plan, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            self.status.set(f"一键瘦身计划已导出：{path}；该计划不包含自动执行授权。")

    def open_report(self):
        path = self.filedialog.askopenfilename(
            title="选择 C Drive Master 分析报告",
            filetypes=[("JSON 报告", "*.json"), ("所有文件", "*.*")]
        )
        if not path:
            return
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
            if "scan" not in report:
                # Backward compatibility with the earlier scan-only report format.
                report = {
                    "scan": report,
                    "opportunities": {"top_opportunities": [], "opportunity_count": 0},
                    "cleanup_preview": {},
                }
            self._load_analysis(report)
            self.status.set(f"已载入报告：{path}")
        except Exception as exc:
            self.messagebox.showerror("报告读取失败", repr(exc))

    def save_report_copy(self):
        if not self.last_report:
            self.messagebox.showinfo("提示", "请先完成分析或打开一份报告。")
            return
        path = self.filedialog.asksaveasfilename(
            title="导出分析报告",
            defaultextension=".json",
            initialfile="cdrive-master-analysis.json",
            filetypes=[("JSON 报告", "*.json")]
        )
        if path:
            Path(path).write_text(
                json.dumps(self.last_report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.status.set(f"报告已导出：{path}")

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.shutdown()

    def _on_close(self):
        """Cancel timers before the window disappears, so Tcl stays silent."""
        self.shutdown()
        try:
            self.root.destroy()
        except Exception:
            pass

    def shutdown(self):
        """Cancel pending timers so closing the window stays silent."""
        self._closed = True
        if self._poll_after_id:
            try:
                self.root.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None
        for after_id in list(self._after_ids):
            try:
                self.root.after_cancel(after_id)
            except Exception:
                continue
        self._after_ids.clear()
        try:
            for after_id in self.root.tk.call("after", "info"):
                self.root.after_cancel(after_id)
        except Exception:
            pass


def launch():
    CDriveMasterApp().run()


def build_cleanup_history_dashboard(ledger_summary: dict | None = None, error: str | None = None) -> dict:
    """Normalize lifetime cleanup ledger metrics for the main dashboard."""
    if error:
        return {
            "available": False,
            "event_count": None,
            "successful_measured_event_count": None,
            "verified_net_free_delta_bytes": None,
            "failed_event_count": None,
            "unmeasured_event_count": None,
            "notice": f"历史账本暂不可读取：{error}；不以 0 代替未知数据。",
        }
    summary = ledger_summary or {}
    by_volume = summary.get("successful_net_free_delta_by_volume") or {}
    c_delta = by_volume.get("C:")
    if c_delta is None and not summary.get("event_count"):
        c_delta = 0
    return {
        "available": True,
        "event_count": int(summary.get("event_count", 0)),
        "successful_measured_event_count": int(summary.get("successful_measured_event_count", 0)),
        "verified_net_free_delta_bytes": c_delta,
        "failed_event_count": int(summary.get("failed_event_count", 0)),
        "unmeasured_event_count": int(summary.get("unmeasured_event_count", 0)),
        "notice": "C盘仅显示已归属的成功事务净变化（含已测备份占用）；未知卷不计入。累计不代表当前空间或纯清理收益。",
    }


def read_cleanup_history_dashboard(ledger_reader=summarize_space_ledger) -> dict:
    try:
        return build_cleanup_history_dashboard(ledger_reader())
    except Exception as exc:
        return build_cleanup_history_dashboard(error=repr(exc))


def build_guided_slimming_workflow(plan: dict | None) -> dict:
    """Create a simple, read-only next-step workflow from an existing review plan."""
    plan = plan or {}
    items = list(plan.get("items") or [])
    system = plan.get("system_governance") or {}
    system_items = list(system.get("items") or [])
    reviewable = [row for row in items if row.get("requires_user_review")]
    safe_review = [row for row in reviewable if str(row.get("risk", "")).casefold() in {
        "low", "低", "medium", "中"
    }]
    high_risk = [row for row in reviewable if row not in safe_review]

    if not plan:
        status = "NEEDS_SCAN"
        next_step = "先运行 C 盘全面体检；当前没有可用的分析计划。"
    elif not items and not system_items:
        status = "NO_ACTIONS"
        next_step = "本次没有识别到待复核项目；可查看扫描异常和空间分布。"
    elif safe_review:
        status = "REVIEW_CACHE_FIRST"
        first = safe_review[0]
        next_step = (
            f"优先复核「{first.get('title', '缓存项目')}」；先生成文件级预检，"
            "确认应用已关闭、文件未占用、备份容量充足后，再由用户单独确认。"
        )
    elif high_risk:
        status = "CAUTIOUS_REVIEW"
        next_step = "当前候选风险或证据不足；先查看详情，不建议直接清理。"
    else:
        status = "SYSTEM_REVIEW_ONLY"
        next_step = "当前只有系统治理建议；休眠、虚拟内存、还原点和 WinRE 必须单独评估。"

    steps = [
        {
            "id": "scan",
            "title": "完成 C 盘体检",
            "state": "完成" if plan else "待执行",
            "destructive": False,
        },
        {
            "id": "review",
            "title": "复核低风险缓存候选",
            "state": f"{len(safe_review)} 项待复核" if safe_review else "暂无低风险候选",
            "destructive": False,
        },
        {
            "id": "system",
            "title": "单独检查 Windows 系统治理",
            "state": f"{len(system_items)} 项单独评估",
            "destructive": False,
        },
        {
            "id": "execute",
            "title": "逐项确认后执行",
            "state": "尚未授权",
            "destructive": True,
        },
        {
            "id": "verify",
            "title": "核对实际空间变化并记录",
            "state": "执行后测量",
            "destructive": False,
        },
    ]
    return {
        "schema": "cdrivemaster.guided-slimming-workflow.v1",
        "status": status,
        "next_step": next_step,
        "steps": steps,
        "reviewable_count": len(reviewable),
        "low_or_medium_risk_count": len(safe_review),
        "higher_or_unknown_risk_count": len(high_risk),
        "system_governance_count": len(system_items),
        "execution_authorized": False,
        "execution_performed": False,
        "automatic_deletion_count": 0,
        "candidate_upper_bounds_are_non_additive": True,
        "notice": (
            "引导流程只安排检查顺序，不会自动删除、迁移或修改 Windows 设置。"
            "每项操作仍需独立文件级预检、用户确认和执行后卷级空间测量。"
        ),
    }
