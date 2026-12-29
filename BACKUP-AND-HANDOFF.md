# C Drive Master — 备份与跨端交接状态

更新时间：2026-12-29
仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster
默认分支：main
当前版本：0.10.5
当前阶段：G8.0.6

## 1. 目的
本文件是所有接手端必须先看的备份状态登记与交接入口。GitHub 是跨端唯一事实来源。任何“已备份/已同步”结论必须以远端文件实际存在、可读取、哈希匹配为依据，不以本地 ZIP、聊天附件或脚本存在作为依据。

## 2. 已经在远端并已回读的资料
- 产品总纲：PROJECT_CHARTER.md
- 协作规则：DEVELOPMENT_RULES.md
- 接续入口：START-HERE.md
- 当前状态：STATUS.md
- 开发交接：HANDOFF.md
- 可直接复制的提示词：HANDOFF-PROMPT-0.10.5.md
- 路线图：docs/ROADMAP.md
- G8.0.5/G8.0.6 发布说明与 Windows 验收清单
- CHANGELOG.md、README.md、SYNC-REPORT-2026-12-29.md
- 自动导入脚本：tools/import_0.10.5_source_to_github.ps1

以上文件已从 GitHub main 分支读取核验。

## 3. 0.10.5 完整源码备份现状（重要）
本地交付 ZIP：CDriveMaster-G8.0.6-packaging-hardening.zip
- 版本：0.10.5
- 清单文件数：227
- 清单逐文件大小与 SHA-256：227/227 通过
- ZIP SHA-256：86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24

**但该 ZIP 尚未存入 GitHub，源码目录也尚未导入 GitHub。** 当前远端 main 分支根目录实测不存在 src/、tests/、packaging/、pyproject.toml 和 G8.0.6 源码 manifest。因此当前远端已备份项目治理/交接文档，但尚未完整备份可运行应用源码；不得宣称仓库已是完整可构建源码镜像。

## 4. P0 备份完成条件
1. 将 0.10.5 源码 ZIP 解压，并确认包内 227 项 manifest。
2. 将 src/、tests/、packaging/、项目配置、启动脚本、历史 manifest 与相关文档按原路径提交。
3. 远端回读目录，确认所有预期路径存在。
4. 远端逐文件重新计算大小与 SHA-256；完整核验 manifest 列出的 227 项。
5. 从远端干净 clone，运行 Python 编译、GUI 导入及自动化测试。
6. 更新本文件、START-HERE、STATUS、SYNC-REPORT、Issue #1，记录导入 commit、文件数、哈希核验结果及干净克隆测试证据。

只有 1–6 全部完成，才能把“完整源码远端备份”标记为 PASS。

## 5. 远端接手入口
新开发端按顺序读取：START-HERE.md → PROJECT_CHARTER.md → DEVELOPMENT_RULES.md → STATUS.md → 本文件 → HANDOFF.md / HANDOFF-PROMPT-0.10.5.md → docs/ROADMAP.md → docs/G8.0.6_RELEASE_NOTES.md → docs/G8.0.5_WINDOWS_ACCEPTANCE.md → GitHub Issue #1。

## 6. 后续开发计划
- G8.0.7（P0）：完整源码远端备份与干净克隆验证。
- G8.1（P1）：Windows 10/11 x64 构建、启动、安装、升级、卸载、DPI、路径兼容验收。
- G8.2（P1）：清理真实执行验收；区分逻辑删除量、理论回收量、卷级实测净变化。
- G8.3（P1）：休眠、虚拟内存、系统还原/卷影副本专项安全验收。
- G8.4（P2）：修复实机缺陷、完善用户报告与恢复闭环。
- G9（P2）：正式发布候选、安装包签名/哈希、发布说明和交付验收。

## 7. 项目隔离与安全
C Drive Master 与 Natural-Stone-Studio 完全独立。禁止交叉提交任何代码、文档、Issue、版本或发布包。不得提交密钥、个人数据、真实用户扫描记录。高风险系统操作只在可恢复测试环境进行，并逐项确认。

## 8. 当前明确结论
**交接入口和后续计划已在远端；完整源码远端备份仍为 BLOCKED，等待 P0 源码导入及回读验证。**