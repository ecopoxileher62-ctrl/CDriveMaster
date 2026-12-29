# GitHub 同步报告 — 2026-12-29（G8.0.6）

仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster

## 已在远端
项目治理与交接文件：README、START-HERE、PROJECT_CHARTER、DEVELOPMENT_RULES、STATUS、HANDOFF、CHANGELOG、docs/ROADMAP、G8.0.5/G8.0.6 发布说明、Windows 验收清单，以及源码导入 Issue #1。

## 最新本地成果（尚未完整进入远端源码树）
- 版本：0.10.5
- 阶段：G8.0.6
- 修复 Inno Setup 安装快捷方式 WorkingDir 指向 {app}。
- 新增安装配置回归测试：快捷方式工作目录与卸载用户数据保护。
- Python 编译通过、GUI 模块导入通过、524 项自动化测试通过（隔离临时 HOME/LOCALAPPDATA）。
- 完整源码交付包：CDriveMaster-G8.0.6-packaging-hardening.zip
- 包内文件：227
- ZIP SHA-256：86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24

## 关键缺口
完整 src/、tests/、packaging/ 等源码目录尚未全部导入并逐文件回读核验。不能把治理文档已同步描述为完整代码同步。请优先处理 GitHub Issue #1。

## Windows 验收
Windows 10/11 EXE、安装包、升级/卸载、DPI、真实清理及高影响系统操作仍未实机验证。524 项自动化测试不等于 Windows 实机验收。

## 项目隔离
C Drive Master 与 Natural-Stone-Studio 完全独立。不得交叉提交任何文件。
