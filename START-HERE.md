# C Drive Master — START HERE

**项目隔离：** 本仓库只属于 C Drive Master（Windows C 盘空间分析与安全治理工具），与 `Natural-Stone-Studio`（天然石材碎拼铺装软件）完全独立。禁止混用代码、任务、版本、日志、Issue/PR 或发布物。

## 当前基线
- 源码版本：0.10.4
- 最近阶段：G8.0.5（Windows 交付构建准备）
- 开发环境自动化测试：522 项通过
- Python 源码编译、GUI 模块导入：通过
- Windows 10/11 EXE、安装包、升级/卸载及真实系统清理：尚未实机验收

## 接续顺序
1. 阅读 `PROJECT_CHARTER.md`、`DEVELOPMENT_RULES.md`、`STATUS.md`。
2. 阅读 `docs/ROADMAP.md`、`docs/G8.0.5_RELEASE_NOTES.md`、`docs/G8.0.5_WINDOWS_ACCEPTANCE.md`。
3. 核对源码版本、测试和 SHA-256 清单。
4. 优先在 Windows 10/11 x64 实机完成构建、安装和安全验收，不先盲目增加功能。
5. 每次开发更新状态、日志、路线图、测试证据和哈希清单并提交 Git。

## 证据等级
- L1：静态源码检查/编译
- L2：自动化测试
- L3：Windows 构建产物
- L4：Windows 10/11 实机验收

L1/L2 不得代替 L3/L4。未完成实机验收不得宣布正式交付。
