# C Drive Master — START HERE

**项目隔离：** 本仓库只属于 C Drive Master（Windows C 盘空间分析与安全治理工具），与 Natural-Stone-Studio（天然石材碎拼铺装软件）完全独立。禁止混用代码、任务、版本、日志、Issue/PR 或发布物。

## 新端接手必读入口
1. 产品总纲：PROJECT_CHARTER.md
2. 开发协作规则：DEVELOPMENT_RULES.md
3. 当前状态：STATUS.md
4. 备份与交接状态登记：BACKUP-AND-HANDOFF.md
5. 完整交接说明：HANDOFF.md
6. 可直接复制的接续提示词：HANDOFF-PROMPT-0.10.5.md
7. 后续开发路线图：docs/ROADMAP.md
8. 同步报告：SYNC-REPORT-2026-12-29.md
9. GitHub Issue #1：完整源码导入与核验（P0）

## 当前基线
- 版本：0.10.5；阶段：G8.0.7（完整源码远端备份）已完成，下一阶段 G8.1（Windows 实机验收）。
- 完整源码导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`（229 项，推送至 origin/main）。
- 远端干净 clone 227 项 SHA-256 核验：227/227 通过；Python 编译与 GUI 模块导入通过。
- 干净 clone 全量自动化测试（Python 3.12.10 Windows）：524 项收集，501 通过、4 跳过、19 失败（Windows 平台分支差异，待 G8.4 复核）；此前 Linux 开发环境 524 项通过属历史证据，不得沿用为本轮结果。
- Windows 10/11 EXE、安装包、升级/卸载及真实系统清理尚未实机验收。
- GitHub main 现在已是完整可构建源码镜像，其他开发端可直接 clone 接续，无需重新导入或从头重写应用。

## 当前最高优先级
G8.1：Windows 10/11 实机安装、运行、升级、卸载与真实清理验收；详见 BACKUP-AND-HANDOFF.md 与 docs/G8.0.5_WINDOWS_ACCEPTANCE.md。不得在源码备份完成后扩张新功能。

## 接续规则
源码备份完成后，按路线图先做 Windows 10/11 实机验收，再修复阻断项；不得先盲目增加功能。每次开发更新状态、日志、路线图、测试证据和哈希清单并提交 Git。

## 证据等级
- L1：静态源码检查/编译
- L2：自动化测试
- L3：Windows 构建产物
- L4：Windows 10/11 实机验收

L1/L2 不得代替 L3/L4。未完成实机验收不得宣布正式交付。