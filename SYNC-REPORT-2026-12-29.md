# GitHub 同步记录 — 2026-12-29

## 仓库
https://github.com/ecopoxileher62-ctrl/CDriveMaster

## 已提交远端
- START-HERE.md
- PROJECT_CHARTER.md
- DEVELOPMENT_RULES.md
- STATUS.md
- HANDOFF.md
- CHANGELOG.md
- README.md
- docs/ROADMAP.md
- docs/G8.0.5_RELEASE_NOTES.md
- docs/G8.0.5_WINDOWS_ACCEPTANCE.md
- 本同步记录

## 当前源码基线
- 版本：0.10.5
- 阶段：G8.0.6
- 本轮修正：安装后快捷方式 WorkingDir 指向 {app}；新增两项安装配置回归测试。
- 开发环境自动化测试：524 项通过（临时隔离 HOME/LOCALAPPDATA 后运行）。
- Python 源码编译、GUI 模块导入：通过。
- Windows 实机验收：未完成。

## 未完成
完整应用源码树（src、tests、packaging 及完整 docs）尚未逐文件进入仓库。已生成本地完整源码交付包，但当前 GitHub 写入接口未提供从本地文件引用直接批量导入二进制/目录树的能力。本仓库当前仍是治理文档同步状态，不是完整源码镜像。

## 后续
1. 完成版本 0.10.5 全部源码树导入并回读核验。
2. 记录源码导入 commit 和文件清单。
3. 完成后再由其他开发端按 START-HERE.md 接续。
4. 优先执行 Windows 10/11 实机验收。

## 项目隔离
严禁将 C Drive Master 内容提交到 Natural-Stone-Studio。
