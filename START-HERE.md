# C Drive Master — START HERE

**项目隔离：** 本仓库只属于 C Drive Master（Windows C 盘空间分析与安全治理工具），与 `Natural-Stone-Studio`（天然石材碎拼铺装软件）完全独立。禁止混用代码、任务、版本、日志、Issue/PR 或发布物。

## 当前基线
- 源码版本：0.10.5
- 最近阶段：G8.0.6（Windows 安装配置缺陷修正）
- 开发环境自动化测试：524 项通过
- Python 源码编译、GUI 模块导入：通过
- Windows 10/11 EXE、安装包、升级/卸载及真实系统清理：尚未实机验收
- **注意：完整应用源码目录尚未导入本仓库，当前仓库不能作为可构建源码镜像使用。**

## 接续顺序
1. 阅读 `PROJECT_CHARTER.md`、`DEVELOPMENT_RULES.md`、`STATUS.md`。
2. 阅读 `docs/ROADMAP.md`、`docs/G8.0.6_RELEASE_NOTES.md`、`docs/G8.0.5_WINDOWS_ACCEPTANCE.md`。
3. 优先解决完整源码树导入任务（见 GitHub Issue）。
4. 源码同步完成后，核对版本、文件清单和 SHA-256。
5. 在 Windows 10/11 x64 实机执行构建与验收，再修复阻断项；不得先盲目增加功能。
6. 每次开发更新状态、日志、路线图、测试证据和哈希清单并提交 Git。

## 证据等级
- L1：静态源码检查/编译
- L2：自动化测试
- L3：Windows 构建产物
- L4：Windows 10/11 实机验收

L1/L2 不得代替 L3/L4。未完成实机验收不得宣布正式交付。
