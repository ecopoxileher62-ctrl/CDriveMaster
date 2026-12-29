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

## 完整源码远端备份状态：BLOCKED — 尚未完成
- 本地 0.10.5 ZIP：227 项 manifest 逐文件大小与 SHA-256 核验通过。
- ZIP SHA-256：86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24。
- GitHub main 目前缺少 src/、tests/、packaging/、pyproject.toml 和 G8.0.6-SHA256-MANIFEST.json。
- 本地 ZIP、会话附件或导入脚本存在，均不等于远端源码备份完成。

## 尚未完成/未验证
- G8.0.7：源码树导入、远端逐文件回读核验、干净克隆测试。
- Windows 10/11 x64 构建与 EXE 实际启动。
- Inno Setup 安装包生成、升级、卸载与数据保留。
- DPI/分辨率矩阵。
- 真实清理、占用文件、部分失败和卷级净变化测量。
- 休眠、虚拟内存、系统还原/卷影副本实机验证。

## 下一步顺序
1. P0：完成 G8.0.7 完整源码远端备份。
2. P1：Windows 10/11 x64 实机执行 docs/G8.0.5_WINDOWS_ACCEPTANCE.md。
3. P1：完成清理真实收益和高影响系统治理专项验收。
4. P2：修复实机缺陷并准备正式发布候选。

524 项自动化测试属于开发环境 L2 证据，不是 Windows 实机验收。