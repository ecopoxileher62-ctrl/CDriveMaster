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

## 完整源码远端备份状态：PASS（G8.0.7 已完成）
- 本轮来源：工作区完整 0.10.5 源码工作树，227 项与 G8.0.6-SHA256-MANIFEST.json 逐文件大小与 SHA-256 核验 227/227 通过（原始 ZIP 本轮未找到，ZIP 本身哈希未能重算）。
- 导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`（`chore: import complete C Drive Master 0.10.5 source tree`），已推送 origin/main。
- 实际导入 229 项（227 项 manifest + G8.0.6-SHA256-MANIFEST.json + .gitattributes）；src/、tests/、packaging/、pyproject.toml、全部启动脚本、G7/G8 历史 manifest 均已入库。
- 从 GitHub main 干净 clone：227/227 项远端大小与 SHA-256 核验通过；Python 编译通过；GUI 模块导入通过。
- 干净 clone 全量自动化测试：524 项收集，501 通过、4 跳过、19 失败（Windows 平台分支差异，详见 BACKUP-AND-HANDOFF.md 与 SYNC-REPORT-2026-12-29.md）。
- 详细证据见 BACKUP-AND-HANDOFF.md。

## 尚未完成/未验证
- Windows 10/11 x64 构建与 EXE 实际启动。
- Inno Setup 安装包生成、升级、卸载与数据保留。
- DPI/分辨率矩阵。
- 真实清理、占用文件、部分失败和卷级净变化测量。
- 休眠、虚拟内存、系统还原/卷影副本实机验证。
- 本轮干净 clone 中 19 项 Windows 平台测试差异整改（G8.4）。

## 下一步顺序
1. P1：Windows 10/11 x64 实机执行 docs/G8.0.5_WINDOWS_ACCEPTANCE.md（G8.1）。
2. P1：完成清理真实收益和高影响系统治理专项验收（G8.2/G8.3）。
3. P2：修复实机缺陷及平台测试差异（G8.4），准备正式发布候选（G9）。

524 项此前通过属于开发环境 L2 证据；本轮干净 clone 实测结果为 501 通过 / 4 跳过 / 19 失败，均不是 Windows 实机 L4 验收。