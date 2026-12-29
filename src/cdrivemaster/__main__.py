import argparse
import json
from .scanner import DriveScanner, save_report
from .cleaning.preview import preview_cleanup_candidates
from .analysis.inventory import analyze_directories
from .analysis.providers import probe_developer_tools, discover_tencent_profiles
from .cleaning.policy import review_candidate_report
from .analysis.windows_system import analyze_windows_system
from .analysis.system_actions import build_component_cleanup_plan, execute_component_cleanup
from .analysis.hibernation import build_hibernation_plan, execute_hibernation_change
from .analysis.environment_check import run_environment_self_check
from .analysis.opportunities import build_opportunity_report
from .analysis.update_cache import build_update_cache_report
from .analysis.space_tracking import capture_space_snapshot, save_space_snapshot, compare_history
from .analysis.ntfs_compression import build_ntfs_compression_plan, execute_ntfs_compression
from .analysis.duplicates import find_exact_duplicates
from .analysis.software_residue import build_software_residue_report
from .migration.staging import build_migration_plan, execute_staging_copy
from .cleaning.transaction import (
    build_quarantine_plan, execute_quarantine_plan, restore_quarantined_files,
    load_quarantine_manifest, CONFIRM_TOKEN as QUARANTINE_CONFIRM_TOKEN
)

def main():
    parser = argparse.ArgumentParser(description="C Drive Master — local read-only storage analyzer")
    parser.add_argument("--gui", action="store_true", help="启动中文桌面界面")
    parser.add_argument("--self-check", action="store_true", help="只读检查本机运行环境和 Windows 功能依赖")
    parser.add_argument("--root", default=r"C:\\", help="扫描根目录，默认 C:\\")
    parser.add_argument("--output", default="cdrive-scan-report.json", help="JSON 报告路径")
    parser.add_argument("--probe-dev-tools", action="store_true", help="只读查询 pip/npm/pnpm/Yarn/Docker 缓存位置或占用")
    parser.add_argument("--find-tencent-data", action="store_true", help="只读定位常见微信/QQ数据目录")
    parser.add_argument("--analyze-appdata", action="store_true", help="只读分析 AppData、常见缓存、腾讯应用和个人目录占用")
    parser.add_argument("--plan-ntfs-compression", metavar="FOLDER", help="为指定用户目录生成只读 NTFS 压缩计划")
    parser.add_argument("--execute-ntfs-compression", metavar="PLAN_JSON", help="执行压缩计划中明确批准的文件")
    parser.add_argument("--approved-compression-paths", default="", help="逗号分隔的精确文件路径")
    parser.add_argument("--confirm-ntfs-compression", default="", help="必须输入 COMPRESS-APPROVED-FILES")
    parser.add_argument("--plan-quarantine", help="从候选报告生成可恢复隔离计划 JSON")
    parser.add_argument("--approved-quarantine-roots", default="", help="逗号分隔的明确批准源目录")
    parser.add_argument("--quarantine-dir", default="", help="同卷隔离目录")
    parser.add_argument("--execute-quarantine", help="执行隔离计划 JSON")
    parser.add_argument("--confirm-quarantine", default="", help="必须输入 QUARANTINE-APPROVED-FILES")
    parser.add_argument("--restore-quarantine", help="根据隔离执行结果/清单 JSON 恢复")
    parser.add_argument("--analyze-update-cache", action="store_true", help="只读分析 Windows 更新下载缓存")
    parser.add_argument("--capture-space", action="store_true", help="记录当前卷空间基线/快照")
    parser.add_argument("--compare-space-history", action="store_true", help="比较最近两条空间快照")
    parser.add_argument("--space-history", default="cdrive-space-history.json", help="空间历史记录文件")
    parser.add_argument("--snapshot-label", default="manual", help="快照标签")
    parser.add_argument("--plan-migration", action="store_true", help="为明确指定的数据目录生成迁移预检计划")
    parser.add_argument("--migration-source", default="", help="要迁移的具体数据/缓存目录")
    parser.add_argument("--migration-target-parent", default="", help="目标磁盘上的父目录")
    parser.add_argument("--migration-require-other-volume", action="store_true", help="要求目标位于不同磁盘卷")
    parser.add_argument("--stage-migration", help="执行迁移计划的复制与 SHA-256 校验；不会切换路径")
    parser.add_argument("--confirm-stage-migration", default="", help="必须精确输入 STAGE-AND-VERIFY")
    parser.add_argument("--analyze-software-residue", action="store_true", help="只读初筛疑似软件卸载残留目录")
    parser.add_argument("--find-duplicates", action="store_true", help="只读查找指定目录中的完全重复大文件")
    parser.add_argument("--duplicate-roots", default="", help="逗号分隔的重复文件扫描目录")
    parser.add_argument("--duplicate-min-mb", type=int, default=1, help="重复文件最小大小，默认 1MB")
    parser.add_argument("--rank-opportunities", action="store_true", help="对现有诊断报告生成只读瘦身收益排行榜")
    parser.add_argument("--cleanup-report")
    parser.add_argument("--hibernation-report")
    parser.add_argument("--winsxs-report")
    parser.add_argument("--appdata-report")
    parser.add_argument("--scan-report")
    parser.add_argument("--plan-hibernation", action="store_true", help="只读生成休眠文件管理计划")
    parser.add_argument("--change-hibernation", choices=["off", "on"], help="修改休眠设置；需明确确认且不可直接恢复原文件状态")
    parser.add_argument("--confirm-hibernation", default="", help="必须精确输入 HIBERNATION-OFF 才执行")
    parser.add_argument("--plan-winsxs-cleanup", action="store_true", help="生成 WinSxS DISM 清理计划，不执行")
    parser.add_argument("--execute-winsxs-cleanup", action="store_true", help="执行 DISM 组件清理；不可撤销")
    parser.add_argument("--confirm-winsxs-cleanup", default="", help="必须精确输入 CLEAN-WINSXS 才执行")
    parser.add_argument("--analyze-windows-system", action="store_true", help="只读分析组件存储、休眠、卷影副本、还原点和更新缓存")
    parser.add_argument("--review-cleanup-report", help="对已有候选 JSON 做保守策略复核，不执行清理")
    parser.add_argument("--preview-cleanup", action="store_true",
                        help="只读生成保守清理候选清单，不会删除文件")
    args = parser.parse_args()

    if args.self_check:
        report = run_environment_self_check(args.root)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"环境预检状态: {report['status']}")
        for item in report["checks"]:
            print(f"[{item['status']}] {item['name']}: {item['detail']}")
        print(f"报告: {args.output}")
        return

    if args.analyze_software_residue:
        report = build_software_residue_report()
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("软件卸载残留初筛完成（只读，不删除、不修改注册表）")
        print(f"候选目录: {report['candidate_folder_count']}")
        print(f"候选逻辑大小: {report['candidate_logical_bytes']}")
        print(f"报告: {args.output}")
        return

    if args.gui:
        from .gui import launch
        launch()
        return

    if args.rank_opportunities:
        def load_optional(path):
            if not path:
                return None
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        report = build_opportunity_report(
            cleanup_preview=load_optional(args.cleanup_report),
            hibernation_plan=load_optional(args.hibernation_report),
            winsxs_plan=load_optional(args.winsxs_report),
            appdata_report=load_optional(args.appdata_report),
            scan_report=load_optional(args.scan_report),
        )
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("瘦身收益排行榜已生成（只读，不执行操作）")
        print(f"候选项目: {report['opportunity_count']}")
        print(f"报告: {args.output}")
        return

    if args.plan_hibernation:
        report = build_hibernation_plan(args.root)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("休眠管理计划已生成；未修改系统设置")
        print(f"预计文件占用: {report['estimated_reclaim_bytes']}")
        print(f"报告: {args.output}")
        return

    if args.change_hibernation:
        plan = build_hibernation_plan(args.root)
        report = execute_hibernation_change(
            plan, confirmation=args.confirm_hibernation,
            enable=(args.change_hibernation == "on"), root=args.root
        )
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"休眠设置结果: {report['status']}")
        print(f"报告: {args.output}")
        return

    if args.plan_winsxs_cleanup:
        report = build_component_cleanup_plan(args.root)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("WinSxS 清理计划已生成；未执行任何系统修改")
        print(f"报告: {args.output}")
        return

    if args.execute_winsxs_cleanup:
        plan = build_component_cleanup_plan(args.root)
        report = execute_component_cleanup(plan, confirmation=args.confirm_winsxs_cleanup)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"WinSxS 清理结果: {report['status']}")
        print(f"报告: {args.output}")
        return

    if args.analyze_windows_system:
        report = analyze_windows_system(args.root)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("Windows 系统空间诊断完成（只读，未修改系统）")
        print(f"诊断项: {len(report['diagnostics'])}")
        print(f"报告: {args.output}")
        return

    if args.review_cleanup_report:
        with open(args.review_cleanup_report, "r", encoding="utf-8") as f:
            source_report = json.load(f)
        report = review_candidate_report(source_report)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("清理策略复核完成（只读，未删除）")
        print(f"复核文件: {report['reviewed_count']:,}")
        print(f"分类汇总: {report['summary']}")
        print(f"报告: {args.output}")
        return

    if args.probe_dev_tools or args.find_tencent_data:
        reports = {}
        if args.probe_dev_tools:
            reports["developer_tools"] = probe_developer_tools()
        if args.find_tencent_data:
            reports["tencent_profiles"] = discover_tencent_profiles()
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(reports, f, ensure_ascii=False, indent=2)
        print("专项诊断完成（只读）")
        print(f"报告: {args.output}")
        return

    if args.analyze_appdata:
        report = analyze_directories()
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("目录分析完成（只读）")
        print(f"扫描条目: {report['scanned_entries']:,}")
        print(f"分析目录: {len(report['findings']):,}")
        print(f"报告: {args.output}")
        return

    if args.preview_cleanup:
        report = preview_cleanup_candidates()
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("候选扫描完成：只读，未删除任何文件")
        print(f"候选文件: {report['candidate_count']:,}")
        print(f"候选逻辑大小: {report['candidate_bytes']:,} bytes")
        print(f"报告: {args.output}")
        return

    scanner = DriveScanner(args.root)
    report = scanner.scan()
    save_report(report, args.output)
    vol = report.get("volume", {})
    totals = report["totals"]
    print("扫描完成（只读）")
    print(f"卷总容量: {vol.get('total_bytes', 0):,} bytes")
    print(f"卷剩余空间: {vol.get('free_bytes', 0):,} bytes")
    print(f"文件数: {totals['file_count']:,}")
    print(f"目录数: {totals['directory_count']:,}")
    print(f"扫描错误: {totals['error_count']:,}")
    print(f"报告: {args.output}")

if __name__ == "__main__":
    main()
