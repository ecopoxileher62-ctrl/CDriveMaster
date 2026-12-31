# C Drive Master — START HERE

## 2026-12-31 — ChatGPT：G9 候选 / C 盘候选空间口径修正

- 基线 `811b4a3b81ebaaaff6ae3f7f26cd73bd1766efc1`。Windows 默认临时文件/浏览器及媒体缓存只读预览原来没有目标卷限制，迁移到 D/E 的缓存可能被计入 C 盘候选；根目录父级链接也可能被跟随。新增目标卷范围，以实际文件系统设备标识比较根、目录及文件；目标卷无法识别则不扫描候选，不退回全卷。默认 Windows 全面分析使用 C:/，显式自定义根仍可独立指定目标卷。沿用长路径扫描辅助函数，拒绝根路径的重解析点和链接。
- 应用缓存报告原来在明细截断时只按保留的文件计算，可能漏掉整个应用。现在采用预览完整分类统计并标记路径不完整，仍保留真实明细，不把候选逻辑量作为净释放量，也不授予清理权限。
- 本轮四项新增测试，旧版 4 failed（两项为目标卷接口缺失，两项为实际结果错误），修复后 53 passed；两处修改源码 compileall 通过，修改源码和测试 blob 与远端一致。真实 Linux 两个文件系统测试：目标卷 100 bytes、另一卷 900 bytes，候选及建议仅统计 100 bytes，另一卷文件保留。截断测试实际候选 350 bytes，旧应用报告仅 200 bytes，新报告 350 bytes，未虚构路径。
- 仅完成通用候选预览及其应用缓存报告链路的范围/统计修复。独立开发工具缓存、历史空间账本按卷区分、跨卷清理的源/目标净变化仍需完善。Windows C/D 实机、重解析点、长路径及最新完整构建/全量回归待验；无新安装包，G9 未放行。
- 开发者 ChatGPT；详见 `docs/G9_RC_PREPARATION.md`。


## 2026-12-31 — ChatGPT：G9 候选 / 高价值瘦身建议与扫描结果优化

- 基线 `3fa63f1d56a99fee30ea9eef8402e861d291fdba`。从安全修复转入产品主线：实际复现三项缺陷（3 failed）：候选明细达到上限后遗漏后来发现的大文件；逐文件建议占满优先队列，掩盖完整目录的瘦身机会；临时文件被错误引导至应用缓存复核。
- 现有只读预览采用有界最小堆保留全扫描中最大的候选文件，按原目录/规则同步累计全部已发现候选数量与逻辑大小；优先建议按目录汇总，文件级明细仍保留，临时文件进入正确专项。旧报告兼容逐文件模式。不增加 UI 入口，不授予自动删除权限，不将候选量当成实际释放量。
- 定向核心回归 35 passed（含新增 3 项）；五处修改源码 compileall 通过；修改源码和新增测试的远端 blob SHA 与本地测试版本一致。另有历史 GUI 兼容测试 4 passed，但 GUI 不是远端最新版本，不计入本轮 35 项。
- 合成 100,000 条同目录候选，建议生成阶段从 100,000 项收敛为 1 项，逻辑总量 100,000,000 bytes 保持不变；旧/新函数三次中位耗时约 0.634s / 0.000033s（不含文件扫描、分组统计或 GUI；非整机扫描性能结论）。
- 已回读远端 GUI 的现有全面分析链路，直接调用本轮修改的预览、建议和队列模块；无需改动 GUI 入口。真实 Windows UI、全量回归、实际 C 盘释放量及新版安装包仍待验。后续优先区分 C 盘与其他卷的候选、跨盘备份净收益、系统级功能真实执行与交付。
- 开发者 ChatGPT。证据见 `docs/G9_RC_PREPARATION.md`；G9 未放行。


## 2026-12-31 — ChatGPT：临时文件隔离/恢复缺陷修复（G9 候选准备）

- 基线 `a8babc69a93606abc62626dbe031eef7f347c61d`。五项真实缺陷在隔离目录中先复现（5 failed），后修复：隔离文件名 manifest.json 被清单覆盖、移动后哈希读取失败导致恢复清单漏项、含 .. 的候选越界移动、含 .. 的清单项被误判可永久删除、固定 manifest.json.tmp 更新路径覆盖历史隔离文件。
- 新批次使用 payload 子目录存储原文件，保持清单字段与旧批次路径兼容；移动后立即登记恢复项，再做哈希校验；隔离、恢复及到期清理拒绝路径越界；到期清单使用独占随机临时文件更新。未放宽 30 天保留期、确认短语或哈希门禁。
- 本轮 5 项新增回归；连同既有定向测试共 49 passed / 6 subtests passed，修改源码 compileall 通过。Linux 隔离测试，非最新全量或 Windows 实机。远端源码/测试 blob 与本地测试版本一致。
- 未完成：断电/进程强杀时的持久事务日志、Windows junction 与并发路径替换、完整 Windows 构建及验收。没有重建安装包。下一轮优先核心瘦身收益和使用体验，Windows 构建环境仍是交付阻断。
- 详细记录：`docs/G9_RC_PREPARATION.md`。开发者 ChatGPT。


## 2026-12-31 — ChatGPT 接续：G8.5 收尾 / G9 候选准备（未放行）

- 接续基线 `ca869df3479870c1bbb10f23c630b4447087da2a`；WorkBuddy 积分耗尽，ChatGPT 接续，保持项目隔离。
- 产品主线优先：修复临时文件清理路径越界（父目录在预览后变成链接、含 .. 的候选、根目录链接）与卷空间测量误报（不同测量目标/卷但容量相同）。未改变确认短语或高影响系统操作门禁。
- 本轮 Linux 隔离定向回归：24 passed，另有 6 subtests passed，新增 6 个测试方法；两处源文件编译通过。不是 Windows 实机结果，也不是最新全量回归。详细证据与限制见 `docs/G9_RC_PREPARATION.md`。
- WorkBuddy 历史全量记录存在 593（STATUS）/595（CHANGELOG）/587（G8.5 报告）差异，待同一提交重新全量测试，不直接相加。
- 远端 0.10.5 发布包保留为历史产物，不能视为本轮源码构建结果。正式 G9 尚未放行。
- 已补齐构建签名顺序与哈希生成问题（先签两个 EXE 再打包，安装包签名后计算 SHA-256）；新增 3 项静态测试，本轮合计 27 passed / 6 subtests passed。下一步在 Windows 构建最新候选包，执行完整回归、安装/启动/卸载和实际清理体验验收；Win10、真实 DPI、休眠和跨盘分页文件专项保持待验。自签名不是公众受信任签名。
- 当前 Linux 容器无法直接 git clone（DNS 不可达），不能操作 WorkBuddy 的 Windows 主机；本轮通过 GitHub API 提交，定向测试使用与远端 blob SHA 一致的相关源码和依赖。不得宣称新安装包已生成。


**项目隔离：** 本仓库只属于 C Drive Master（Windows C 盘空间分析与安全治理工具），与 Natural-Stone-Studio（天然石材碎拼铺装软件）完全独立。禁止混用代码、任务、版本、日志、Issue/PR 或发布物。

## 新端接手必读入口
1. 产品总纲：PROJECT_CHARTER.md
2. 开发协作规则：DEVELOPMENT_RULES.md
3. 当前状态：STATUS.md
4. 备份与交接状态登记：BACKUP-AND-HANDOFF.md
5. 完整交接说明：HANDOFF.md
6. 可直接复制的接续提示词：HANDOFF-PROMPT-0.10.5.md
7. 后续开发路线图：docs/ROADMAP.md
8. 同步报告：SYNC-REPORT-2026-12-29.md
9. GitHub Issue #1：完整源码导入与核验（P0）

## 当前基线
- 版本：0.10.5；阶段：G8.0.7（完整源码远端备份）已完成，下一阶段 G8.1（Windows 实机验收）。
- 完整源码导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`（229 项，推送至 origin/main）。
- 远端干净 clone 227 项 SHA-256 核验：227/227 通过；Python 编译与 GUI 模块导入通过。
- G8.0.7 已正式关闭：19 项失败逐项分析并闭环（9 项真实业务缺陷 + 10 项测试环境假设），回归 520 passed / 4 skipped / 0 failed；详见 `docs/G8.0.7_DEFECT_LIST.md` 与 `docs/G8.0.7_TEST_REPORT.md`。GitHub Issue #1 已关闭。
- G8.1 进行中：Windows 11 x64 便携版重建成功（ZIP SHA-256 `218e21f67d22bc6e33bdc3fe7f3558f3f1d6c01e675057aa1f3a687cd70873ac`），修复两个 EXE 缺失 DPI 感知声明的真实打包缺陷；隔离可恢复环境端到端清理/回滚/恢复/隔离区验收 4/4 PASS；Inno Setup 编译器门禁已解除，完整构建与安装/升级/卸载链路 17/17 PASS。详见 `docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md` 与 `docs/G8.1_ISOLATED_ACCEPTANCE_REPORT.md`。
- G8.2 / G8.3 隔离环境 PASS：新增 `tools/acceptance/g82_g83_isolated_acceptance.py`（13/13 PASS），修复 5 项高影响系统变更审计日志与 VSS 风险披露缺陷；pytest 527 passed / 4 skipped / 0 failed。详见 `docs/G8.2_G8.3_ISOLATED_ACCEPTANCE_REPORT.md` 与 `docs/G8.2_G8.3_DEFECT_LIST.md`。
- 已完成（Windows 11 x64 隔离 L4）：Inno Setup 安装包生成、安装 0.10.5、覆盖升级 0.10.6、卸载与用户数据保留 17/17 PASS。详见 `docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.md`。
- 已完成（G8.4 L4 实机）：`tools/acceptance/l4_live_acceptance.py` 6/6 PASS；修复主窗口裁切、>260 字符长路径全面失败、关闭 Tcl 报错三项真实缺陷；回归 541 passed / 4 skipped。详见 `docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.md`。
- 已完成（G8.2）：系统级只读能力补齐（还原点识别、卷影占用、恢复分区保护）并接入界面「恢复能力现状」；普通用户 + 中文用户名安装/升级/卸载全链路实测通过。交付索引 `docs/G8.2_DELIVERY_INDEX.md`。
- 未完成：Windows 10、真实显示器 DPI 切换与分辨率矩阵、高影响系统治理实机验收、安装包代码签名。
- GitHub main 现在是完整可构建源码镜像，其他开发端可直接 clone 接续。

## 当前最高优先级
G8.1 L4：在允许 Inno Setup 编译器且可恢复的独立 Windows 10/11 测试机完成安装包、升级/卸载、真实 DPI/路径矩阵；随后按 `tools/acceptance/g82_g83_isolated_acceptance.py` 对应场景执行 G8.2/G8.3 真实 L4 验收。不得扩张新功能。

## 接续规则
源码备份完成后，按路线图先做 Windows 10/11 实机验收，再修复阻断项；不得先盲目增加功能。每次开发更新状态、日志、路线图、测试证据和哈希清单并提交 Git。

## 证据等级
- L1：静态源码检查/编译
- L2：自动化测试
- L3：Windows 构建产物
- L4：Windows 10/11 实机验收

L1/L2 不得代替 L3/L4。未完成实机验收不得宣布正式交付。