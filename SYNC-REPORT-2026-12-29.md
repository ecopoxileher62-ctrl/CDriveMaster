# GitHub 同步报告 — 2026-12-29（G8.0.6）

仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster

## 已提交到远端
项目治理与接续文件：README、START-HERE、PROJECT_CHARTER、DEVELOPMENT_RULES、STATUS、HANDOFF、HANDOFF-PROMPT-0.10.5、CHANGELOG、docs/ROADMAP、G8.0.5/G8.0.6 发布说明、Windows 验收清单，以及完整源码导入 Issue #1。

## 本轮已核验的完整源码交付包
- 文件：CDriveMaster-G8.0.6-packaging-hardening.zip
- 项目版本：0.10.5
- ZIP 内文件数：227
- G8.0.6 manifest：227 条
- 逐文件大小与 SHA-256 校验：227/227 通过，0 个缺失或不匹配
- ZIP SHA-256：86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24

源码包现已作为本轮会话附件提供给接手端；但尚未提交为 GitHub 仓库内的源码树。附件可用于下载和导入，不能等同于远端仓库已包含 src/、tests/、packaging/。

## 最新开发成果
- 版本：0.10.5
- 阶段：G8.0.6
- Inno Setup 安装快捷方式 WorkingDir 修正为 {app}。
- 新增安装配置回归测试，覆盖快捷方式工作目录与卸载用户数据保护。
- Python 编译通过、GUI 模块导入通过、524 项自动化测试通过（隔离临时 HOME/LOCALAPPDATA）。

## 仍未完成
1. 将 227 个文件完整导入 GitHub 源码树，并逐文件回读核验。
2. Windows 10/11 EXE、安装包、升级/卸载、DPI、真实清理及高影响系统治理实机验收。

## 证据边界
524 项自动化测试属于开发环境 L2 证据，不是 Windows 实机 L4 验收。没有 Windows 实机证据不得宣布正式交付。

## 项目隔离
C Drive Master 与 Natural-Stone-Studio 完全独立，禁止交叉提交。


## 备份与交接入口强化（2026-12-29）
- 新增 BACKUP-AND-HANDOFF.md，作为远端备份状态登记、接手入口和后续开发计划的权威页面。
- 更新 START-HERE.md、STATUS.md、HANDOFF.md、docs/ROADMAP.md，统一标明源码备份仍为 BLOCKED。
- 明确远端文档备份与完整应用源码备份的区别；GitHub main 尚缺 src/、tests/、packaging/、pyproject.toml 和 G8.0.6 manifest。
- 完整源码远端备份的关闭条件：227 项逐文件哈希回读 + 干净 clone + 编译/GUI 导入/测试复跑。
