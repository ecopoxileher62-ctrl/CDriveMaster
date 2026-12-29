# C Drive Master — 当前开发状态

更新时间：2026-12-29

## 当前基线
- 项目版本：0.10.5
- 阶段：G8.0.6 — Windows 交付配置缺陷修正
- 自动化测试：524 项通过（隔离临时 HOME/LOCALAPPDATA 的开发环境）
- Python 源码编译：通过
- GUI 模块导入：通过

## 本轮修正
- 安装后主程序和安全瘦身中心快捷方式工作目录统一指向应用安装目录。
- 增加安装配置回归测试，验证快捷方式工作目录和卸载用户数据保护配置。
- 安装脚本不包含卸载时删除用户数据目录的规则。

## 已经远端备份并回读核验
- 产品总纲、协作规则、README、START-HERE、STATUS、HANDOFF、HANDOFF-PROMPT。
- CHANGELOG、ROADMAP、G8.0.5/G8.0.6 发布说明、Windows 验收清单。
- 同步报告、自动导入脚本。
- 详细清单见 BACKUP-AND-HANDOFF.md。

## 完整源码远端备份状态：PASS（G8.0.7 已完成并正式关闭）
- 导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`（229 项，origin/main）；交接 commit：`0834b3627ef7060d50380bc0b41fa7b90b7cc0f7`；G8.0.7 收尾 commit 见下方最新记录。
- 远端干净 clone 227/227 SHA-256 核验通过；Python 编译与 GUI 导入通过；GitHub Issue #1 已关闭。
- 19 项 Windows 自动化测试失败逐项结论见 `docs/G8.0.7_DEFECT_LIST.md`：9 项真实业务缺陷 + 10 项测试环境假设问题，全部修复；回归 **520 passed, 4 skipped, 0 failed**。测试报告见 `docs/G8.0.7_TEST_REPORT.md`。

## G8.1 当前进度（进行中）
- Windows 11 x64 便携版重建成功（ZIP SHA-256 `218e21f67d22bc6e33bdc3fe7f3558f3f1d6c01e675057aa1f3a687cd70873ac`），修复两个 EXE 缺失 DPI 感知声明的真实打包缺陷；新增 `packaging/windows/cdm_windows.manifest` 与回归测试。
- 隔离可恢复环境端到端验收 4/4 PASS（跨卷缓存备份与源清理、卷级净变化测量、删除失败回滚、中断恢复冲突阻断、同卷隔离与不覆盖恢复、中文/空格/深层路径启动）；便携 ZIP 解压与两个 EXE 启动 PASS。详见 `docs/G8.1_ISOLATED_ACCEPTANCE_REPORT.md`。
- 回归测试：pytest 521 passed / 4 skipped / 0 failed；构建脚本 unittest discover 525 tests OK (skipped=4)。
- 5 项只读系统诊断与高影响操作确认机制核验通过；未对用户生产机执行任何真实清理或高影响系统修改。

## G8.2 / G8.3 隔离验收进度（进行中，隔离环境 L2 PASS）
- 新增可复用验收套件 `tools/acceptance/g82_g83_isolated_acceptance.py`：**13/13 PASS**，含空间测量与账本、占用/确认门禁、失败回滚、中断恢复、同卷隔离，以及休眠/分页/还原点/VSS/DISM 高影响操作安全门（mock 命令，不修改生产机）。
- 修复 5 项真实缺陷：三个高影响系统变更入口补齐可校验审计日志、VSS 官方风险披露与最终 journal 安全元数据保留；新增 6 项回归测试。详见 `docs/G8.2_G8.3_DEFECT_LIST.md`。
- 全量回归：**527 passed / 4 skipped / 0 failed**。报告见 `docs/G8.2_G8.3_ISOLATED_ACCEPTANCE_REPORT.md`。
- 100/125/150/200% 模拟 Tk scaling 布局构造 PASS；高缩放下内容请求尺寸大于固定初始窗口，列为待实机视觉确认的易用性风险。

## G8.1 Inno Setup 安装包链路（隔离 L4 PASS）
- 纠正前次误判：Inno Setup 7.1.1 安装 ExitCode=4 是已有实例触发 EAbort，非安全策略拦截；静默安装 `ISCC.exe` EXIT=0。
- 完整执行 `build_windows.ps1` EXIT=0：`unittest discover` **531 tests OK (skipped=4)**；便携 ZIP SHA-256 `f0f590be0252ec606d6d3b5f620a9717163789ead762d87e0d09ee616d79c302`；安装包 `CDriveMaster-0.10.5-Windows-x64-Setup.exe` SHA-256 `eba2eb5f22fa3130ba40601821a64f6f116642c0142aec6e27987215fe3a5637`。
- 新增 `tools/acceptance/windows_installer_acceptance.py`：隔离沙箱真实 Setup.exe 安装 0.10.5 → 同 AppId 覆盖升级 0.10.6 → 静默卸载，**17/17 PASS**；程序文件、快捷方式、注册表版本与用户数据 SHA-256 逐项核验。详见 `docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.md`。

## 尚未完成/未验证
- Windows 10 x64 构建与运行；真实 100/125/150/200% DPI 与分辨率矩阵（本轮仅验证 manifest 声明）。
- `LongPathsEnabled=0` 下 >260 字符 Win32 长路径实测。
- 生产环境真实清理收益、占用文件与卷级净变化测量（G8.2，隔离环境已通过）。
- 休眠、虚拟内存、系统还原/卷影副本专项高影响实机验收（G8.3，须在可恢复测试环境）。

## 下一步顺序
1. P1：在独立 Windows 10/11 测试机完成 docs/G8.0.5_WINDOWS_ACCEPTANCE.md 剩余项（Windows 10 构建、真实 DPI 与分辨率矩阵、长路径、普通用户权限安装、高影响系统治理）。
2. P1：在可恢复测试机完成 G8.2/G8.3 的真实 L4 验收（按 `tools/acceptance/g82_g83_isolated_acceptance.py` 对应场景执行真实系统操作并留存证据）。
3. P2：修复实机缺陷（G8.4），准备正式发布候选（G9）。

L1/L2 证据不得代替 L3 Windows 构建与 L4 Windows 实机验收；当前未通过 G8.1 完整验收，不得宣布正式交付。