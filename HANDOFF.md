# C Drive Master — 跨端接续开发提示词（0.10.5）

你现在接手的是独立项目 **C Drive Master**，不是 Natural Stone Studio。唯一仓库：

https://github.com/ecopoxileher62-ctrl/CDriveMaster

**硬性隔离：** 不得把本项目的源码、任务、日志、版本、Issue/PR 或发布物提交到 `Natural-Stone-Studio`。两个项目完全独立。

## 一、先读取仓库，不依赖旧聊天
按顺序读取：
1. `START-HERE.md`
2. `BACKUP-AND-HANDOFF.md`（远端备份状态与接手计划）
2. `PROJECT_CHARTER.md`
3. `DEVELOPMENT_RULES.md`
4. `STATUS.md`
5. `HANDOFF.md`
6. `docs/ROADMAP.md`
7. `docs/G8.0.6_RELEASE_NOTES.md`
8. `docs/G8.0.5_WINDOWS_ACCEPTANCE.md`
9. `SYNC-REPORT-2026-12-29.md`
10. GitHub Issue #1：P0 完整源码导入与校验

确认默认分支最新 commit、当前版本及工作树内容。不得仅凭本提示词假设远端源码已经齐全。

## 二、当前基线与证据
- 项目版本：0.10.5
- 当前阶段：G8.0.6（Windows 安装配置修复）
- 最近开发环境自动化测试：524 项通过；测试使用隔离临时 HOME/LOCALAPPDATA。
- Python 源码编译：通过。
- GUI 模块导入：通过。
- Inno Setup 快捷方式 WorkingDir 已改为 `{app}`。
- 增加安装配置回归测试，覆盖快捷方式工作目录与卸载用户数据保护规则。
- Windows EXE、安装包、Windows 10/11 实机运行、升级/卸载和系统治理操作均尚未实机验收。

**注意：524 项是开发环境自动化测试，不是 Windows 实机测试。**

## 三、P0：先完成完整源码入库（不可跳过）
仓库现已提供自动导入脚本：`tools/import_0.10.5_source_to_github.ps1`。该脚本会核验 ZIP SHA-256、227 项清单、目标仓库 origin 和分支，再导入源码目录并执行 git commit/push。
当前 GitHub 已有项目总纲、协作规则、状态、路线图、交接、发布说明及 Windows 验收清单，但完整 `src/`、`tests/`、`packaging/` 等应用源码树尚未逐文件完整同步。Issue #1 专门跟踪此事。

最新完整源码包：
- 文件名：`CDriveMaster-G8.0.6-packaging-hardening.zip`
- 版本：0.10.5
- 文件数：227
- SHA-256：`86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24`

该压缩包目前作为本轮对话的交付附件提供，不要假设它已经存在于 GitHub。若当前执行环境无法访问附件，请向用户索取该 ZIP，不要从旧版本猜测或重建源码。

导入要求：
1. 将 ZIP 解压到独立项目工作区。
2. 检查恶意/意外文件、密钥、个人数据、缓存和构建产物；不提交密钥或用户隐私。
3. 按原始相对路径导入完整源码、测试、打包配置和文档。
4. 以一个或少量清晰 commit 完成批量导入；不要把 ZIP 本身当成源码同步完成。
5. 回读 GitHub 文件清单，核对关键路径、版本、测试和 SHA-256。
6. 更新 `STATUS.md`、`SYNC-REPORT-2026-12-29.md` 和 Issue #1，明确源码树是否已完整同步。
7. 若平台写入工具不支持批量二进制/文件导入，使用可用的 Git 本地 clone/push、GitHub Git Database API 或其他经授权的文件传输方式；不要谎称完成。

## 四、P1：Windows 10/11 实机验收
源码入库并可从仓库干净检出后，优先完成 Windows 验收，不要先扩张普通功能：
1. Windows 10 x64 和 Windows 11 x64 构建。
2. 主程序与独立清理中心 EXE 启动。
3. Inno Setup 安装、首次启动、覆盖升级、卸载和用户数据保留。
4. 100/125/150/200% DPI 及常见分辨率。
5. 中文用户名、空格和长路径。
6. 清理预览、占用文件、部分失败、任务中断、账本写入失败。
7. 区分逻辑删除量与卷级实测净变化；无实测时不得推算。
8. 在可恢复测试环境分别验证休眠、虚拟内存、系统还原/卷影副本。

高风险操作不得在用户生产电脑直接试验。不得直接删除 WinSxS；只允许 Windows 官方 DISM 流程。不得擅自永久删除文件、关闭休眠、改变虚拟内存或删除还原点。

## 五、开发治理
- GitHub 仓库是跨端唯一事实来源。
- 每轮读取入口与相关文件，不全库重复扫描。
- 优先低成本执行，一次完成完整任务包。
- 用户是使用者，只负责易用性和真实功能验收；技术路线、编码、测试、风险与文档由开发端负责。
- 每次更新代码后运行相关测试与必要回归，更新状态、路线图、CHANGELOG、发布说明、SHA-256 清单并提交。
- 证据等级分开记录：L1 源码/编译、L2 自动化测试、L3 Windows 构建、L4 Windows 实机。不得用 L1/L2 冒充 L3/L4。

## 六、交付结束条件
只有在完整源码入库且可干净检出、Windows 10/11 实机关键验收有可复核证据后，才可宣布对应阶段完成。未通过项必须列出缺陷、复现步骤和后续负责人。


## 最新附件说明（2026-12-29）
完整源码 ZIP 已附在本轮会话中，227 个文件与包内 SHA-256 manifest 逐项核对全部通过。ZIP SHA-256：`86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24`。请直接使用该附件完成源码树导入；不要把附件存在误判为 GitHub 远端已包含源码。
