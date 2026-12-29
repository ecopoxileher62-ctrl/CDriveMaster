# GitHub 同步报告 — 2026-12-29（G8.0.7 源码导入完成）

仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster
默认分支：main

## 一、本轮结果摘要
| 项目 | 结果 |
|---|---|
| 是否找到正确的 0.10.5 源码 | 是：工作区完整源码工作树 `CDriveMaster-G8.0.6-packaging-hardening/CDriveMaster`，版本 0.10.5，227 项 manifest 逐项校验通过 |
| ZIP SHA-256 是否匹配 | 本轮工作区未找到原始 ZIP，无法重算 ZIP SHA-256；历史记录值 `86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24` 仅作参考 |
| 实际导入 GitHub 的文件数量 | 229 项（227 项 manifest + G8.0.6-SHA256-MANIFEST.json + .gitattributes），其中新增 222、修改 7；导入后 main 共 237 文件 |
| 源码导入 commit SHA | `4fabc816a914e41f36c2e93d895cef601f6b930b` |
| 远端 227 项哈希核验结果 | 干净 clone 后 227/227 大小与 SHA-256 一致，0 缺失、0 不匹配 |
| 干净 clone 是否成功 | 成功，HEAD 为 `4fabc816a914e41f36c2e93d895cef601f6b930b` |
| 自动化测试实际通过数量 | 524 项收集，501 通过、4 跳过、19 失败（Python 3.12.10 Windows，pytest 9.2.0，隔离 HOME/LOCALAPPDATA） |
| GitHub 交接入口 | 完整（治理文档 + BACKUP-AND-HANDOFF.md + Issue #1 更新） |

## 二、导入内容
- `src/`：83 项完整应用源码
- `tests/`：105 项自动化测试
- `packaging/`：4 项 Windows 打包配置（build_windows.ps1、Inno Setup、PyInstaller spec）
- `pyproject.toml` 及全部启动脚本（run_scan.bat、启动 C Drive Master.bat、安全瘦身中心.bat、安装并启动 C Drive Master.bat）
- docs/：15 项开发文档（含 G7/G8 发布说明、ROADMAP、Windows 验收清单）
- G7.4.1～G8.0.6 共 12 份历史 SHA-256 清单 + G8.0.6-SHA256-MANIFEST.json
- `.gitattributes`（`* -text`）与仓库 `core.autocrlf=false`，保证跨平台哈希一致
- 排除：Python 缓存、临时文件、无关个人数据、密钥/Token/密码、真实用户扫描数据；敏感模式扫描出的 16 处均为应用安全确认口令常量（CONFIRM_TOKEN 业务常量），非凭据

## 三、远端核验与干净 clone 测试
1. 从 `https://github.com/ecopoxileher62-ctrl/CDriveMaster.git` 重新干净 clone，确认 HEAD=`4fabc816a914e41f36c2e93d895cef601f6b930b`，共 237 个文件。
2. 逐文件比对 `G8.0.6-SHA256-MANIFEST.json` 227 项：0 缺失、0 大小/SHA-256 不匹配。
3. `python -m compileall -q src tests`：通过。
4. GUI 模块导入 `cdrivemaster.gui`、`cleaner_center`、`gui_entry`、`cleaner_entry`：通过。
5. `python -m pytest -q`（Python 3.12.10 x64 Windows，隔离 HOME/LOCALAPPDATA）：**501 passed, 4 skipped, 19 failed in 72.53s**。
   - 19 项失败均为 Windows 环境与原 Linux 开发环境平台分支差异（`os.name`、Windows 命令调用、NTFS 硬链接/重解析点、管理员权限分支；`test_windows_system.py` 触发的 `sc.exe` 被本机安全策略拦截）。
   - 此前 Linux 开发环境 524 项通过属于历史 L2 证据，不能直接沿用为本轮结果。

## 四、治理文档处理
导入 commit 为使 227 项逐字节对齐 manifest，替换了 7 个同名治理/文档文件；随后的交接更新 commit 已恢复远端较新的治理版本，并更新 `BACKUP-AND-HANDOFF.md`、`START-HERE.md`、`STATUS.md`、`HANDOFF.md`、`docs/ROADMAP.md` 与 Issue #1。最终 main 上 220/227 与原始 manifest 一致，7 项为有意保留的远端较新治理文档；全部源码、测试、打包配置、启动脚本与历史 manifest 与原始 manifest 完全一致。

## 五、G8.0.7 收尾与 G8.1 进度（同日追加）
- GitHub Issue #1 已真实更新并关闭（状态 closed，含导入 commit、229 项、227/227 哈希、编译/GUI 导入/测试证据）。
- 19 项失败逐项闭环：9 项真实业务缺陷（`DirEntry.stat()` 在 Windows 不返回 `st_nlink/st_dev/st_ino`）+ 10 项测试环境假设；见 `docs/G8.0.7_DEFECT_LIST.md`。
- 回归测试：**520 passed, 4 skipped, 0 failed**；报告 `docs/G8.0.7_TEST_REPORT.md`。
- Windows 11 x64 便携版构建成功（ZIP SHA-256 `de24c59877a1857485f6584309a2401b768e8e71e45fc54775ae73c208a6a6b6`），主程序与独立清理中心 EXE 启动冒烟通过，5 项只读系统诊断全部 OK；见 `docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md`。

## 六、仍未完成
1. G8.1：Windows 10 x64 构建、Inno Setup 安装包、安装/升级/卸载、DPI 与路径兼容实机验收。
2. G8.2：真实清理效果、空间释放、失败恢复验收。
3. G8.3：休眠、虚拟内存、系统还原/卷影副本专项安全测试。
4. G8.4：修复实机缺陷。
5. G9：正式发布候选。

## 七、证据边界与项目隔离
L1 编译 / L2 自动化测试 / L3 Windows 构建产物 / L4 Windows 实机验收分开记录；L1/L2 不得代替 L3/L4，未通过实机验收不得宣布正式交付。
C Drive Master 与 Natural-Stone-Studio 完全独立，禁止交叉提交。
