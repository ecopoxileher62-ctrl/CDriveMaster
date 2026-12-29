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
- Windows 11 x64 便携版构建成功，主程序与安全瘦身中心 EXE 启动冒烟通过；5 项只读系统诊断全部 OK。
- 构建脚本 4 项真实缺陷已修复。详见 `docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md`。
- 本轮未对用户生产机执行任何真实清理或高影响系统修改。

## 尚未完成/未验证
- Windows 10 x64 构建与运行；Inno Setup 安装包生成、升级、卸载与数据保留。
- DPI/分辨率矩阵、中文用户名/空格/长路径矩阵。
- 真实清理、占用文件、部分失败与卷级净变化测量（G8.2）。
- 休眠、虚拟内存、系统还原/卷影副本专项高影响验收（G8.3，须在可恢复测试环境）。

## 下一步顺序
1. P1：在独立 Windows 10/11 测试机完成 docs/G8.0.5_WINDOWS_ACCEPTANCE.md（G8.1）。
2. P1：完成清理真实收益和高影响系统治理专项验收（G8.2/G8.3）。
3. P2：修复实机缺陷（G8.4），准备正式发布候选（G9）。

L1/L2 证据不得代替 L3 Windows 构建与 L4 Windows 实机验收；当前未通过 G8.1 完整验收，不得宣布正式交付。