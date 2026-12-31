# C Drive Master — Development Roadmap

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


## G8.0.4 — 清理历史中心
- 清理历史查询、筛选、导出。
- 逻辑删除量与卷级实测净变化分开记录。

## G8.0.5 — Windows 交付构建准备
- Windows 10/11 x64 构建前置检查。
- Python 3.11+ x64、Tkinter、自检和自动化测试门禁。
- 主程序与独立清理中心 EXE 完整性检查。
- 便携包 SHA-256；Inno Setup 安装包构建。
- 实机验收清单覆盖安装/升级/卸载、DPI、清理和高影响系统治理。

## G8.0.6 — Windows 交付配置缺陷修正
- 安装后快捷方式 WorkingDir 统一指向 {app}。
- 增加快捷方式工作目录和卸载数据保护的回归测试。
- 项目版本推进至 0.10.5。
- 开发环境 524 项自动化测试通过。源码级修正完成，Windows 实机未验收。

## G8.0.7 — 完整源码远端备份（P0 / 正式关闭）
- 导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`（229 项，推送 origin/main）。
- 远端干净 clone 227 项文件大小与 SHA-256 核验：227/227 通过；编译与 GUI 导入通过；Issue #1 已关闭。
- 19 项 Windows 测试失败逐项分析闭环（9 项真实业务缺陷 + 10 项测试环境假设），回归 520 通过 / 4 跳过 / 0 失败。
- 证据：`docs/G8.0.7_DEFECT_LIST.md`、`docs/G8.0.7_TEST_REPORT.md`。
- 结论：完整源码远端备份完成并正式关闭，其他开发端可独立 clone 接续。

## G8.1 — Windows 实机安装、运行、升级、卸载验收（P1 / 进行中，负责人：Windows 实机验收开发端）
- 已完成：Windows 11 x64 便携版构建与 DPI manifest 缺陷修复、两个 EXE 启动与 ZIP 解压启动、隔离可恢复环境端到端清理/回滚/恢复/隔离区验收（4/4 PASS）、中文空格深层路径启动、5 项只读系统诊断与高影响确认机制核验；回归 521 通过 / 4 跳过。详见 `docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md` 与 `docs/G8.1_ISOLATED_ACCEPTANCE_REPORT.md`。
- 已完成（Windows 11 x64 隔离 L4）：Inno Setup 7.1.1 编译与完整 `build_windows.ps1` EXIT=0，安装包 SHA-256 `eba2eb5f22fa3130ba40601821a64f6f116642c0142aec6e27987215fe3a5637`；`tools/acceptance/windows_installer_acceptance.py` 安装 0.10.5 → 覆盖升级 0.10.6 → 卸载与用户数据保留 17/17 PASS。详见 `docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.md`。
- 待完成：
1. Windows 10 x64 完整构建与运行。
2. Inno Setup 安装包在 Windows 10 x64 与普通用户权限下的构建、安装、首次启动、覆盖升级、卸载和数据保留复验（Windows 11 x64 隔离 L4 已通过）。
3. 真实显示器 100/125/150/200% DPI 切换与分辨率矩阵（`LongPathsEnabled=0` 下的 >260 字符路径已在 G8.4 实测修复并验证）。

## G8.2 — 真实清理效果、空间释放及失败恢复验收（P1 / 隔离环境 PASS，L4 待执行，负责人：Windows 实机验收开发端）
- 隔离可恢复环境已通过：空间测量与账本、占用/确认门禁、部分失败回滚、中断恢复冲突阻断、同卷隔离恢复；回归 527 passed / 4 skipped。
- 证据：`tools/acceptance/g82_g83_isolated_acceptance.py`、`docs/G8.2_G8.3_ISOLATED_ACCEPTANCE_REPORT.md`。
- 待 L4：在可恢复 Windows 10/11 测试机执行真实清理收益、账本写入失败与卷级净变化测量。

## G8.3 — 休眠、虚拟内存、系统还原和卷影副本专项测试（P1 / 沙箱实机已完成，负责人：Windows 实机验收开发端）
- 隔离环境已用 mock 命令验证四类高影响操作与 DISM 的只读计划、确认短语/管理员门禁、风险说明、变更前快照、可校验审计日志、失败/超时不误报成功及重启后只读复核逻辑。
- 修复 5 项真实缺陷（审计日志缺失与 VSS 风险披露不足），清单见 `docs/G8.2_G8.3_DEFECT_LIST.md`。
- **已在 Windows Sandbox 隔离环境内真实执行**：分页文件系统托管→显式配置→回退通过；还原点 0→1 创建通过；卷影配额 4,284,229,878→8,568,459,756→回退 4,284,229,878 字节通过；休眠因沙箱固件不支持而如实标记不适用。报告 `docs/G8.3.3_SANDBOX_HIGH_IMPACT_REPORT.md`，证据 `docs/sandbox/`。
- 同轮修复 10 项真实缺陷，其中 `analysis/vss_storage.py` 的英文卷头解析缺陷会影响英文系统上的卷影占用显示（已补 3 项中英文回归测试）。
- 待补：支持休眠与多卷的带快照 Hyper-V 客户机（休眠关闭/释放、分页文件跨盘迁移）。

## G8.2 — 系统级核心功能验收与产品完善（P1 / 本机可执行项已完成，负责人：应用开发端）
- 已完成：系统级只读能力补齐（还原点识别、卷影存储占用与恢复分区保护）并接入界面；普通用户 + 中文用户名安装/升级/卸载/数据保护全链路实测；L4 实机 6/6、安装链路 17/17、隔离 13/13、回归 554 passed / 4 skipped；交付三份报告与交付索引。
- 证据：`docs/G8.2_WINDOWS_ACCEPTANCE_REPORT.md`、`docs/G8.2_SYSTEM_CORE_FUNCTION_REPORT.md`、`docs/G8.2_CLEANUP_SAFETY_LOOP_REPORT.md`、`docs/G8.2_DELIVERY_INDEX.md`、`docs/evidence/standard-user-acceptance-2026-12-30.json`。
- 待完成：Windows 10 x64 构建与运行、真实 DPI 切换与多分辨率矩阵、高影响系统治理真实变更（带快照环境）、安装包代码签名。

## G8.3 — 交付包发布与兼容收尾（P1 / 本机可执行项已完成，负责人：应用开发端）
- 已完成：发布包入库 `release/0.10.5/`（安装包 + 便携包 + 完整 SHA-256 清单，干净 clone 校验通过）；交付包自动核验 15/15 PASS；两个 EXE 补齐 Windows 版本资源（0.10.5）并在构建时校验一致性；新增高影响系统治理真实变更验证脚本与系统治理页真实截图证据。
- G8.3 最终验收完成：干净 clone 恢复与可运行（发布包冒烟 13/13、接续自检 7/7）；真实窗口尺寸矩阵 9/9（1366×768 / 1920×1080 / 2560×1440）；代码签名流程自动化就绪（真实状态 NotSigned，缺证书与 signtool）。
- 证据：`docs/G8.3_STAGE_REPORT.md`、`docs/G8.3_ACCEPTANCE_REPORT.md`、`docs/G8.3_TEST_ENVIRONMENT_REQUIREMENTS.md`、`docs/G8.3_DELIVERY_PACKAGE_VERIFICATION.json`、`docs/G8.3_GUI_SIZE_MATRIX.json`、`docs/G8.3_CODE_SIGNING_STATUS.json`、`docs/l4-evidence/system-governance.png`。
- 待完成：带快照虚拟机执行 `tools/acceptance/g83_high_impact_live_verification.ps1`；Windows 10 x64 与真实 DPI 切换矩阵；安装包代码签名与 G9 发布候选。
- G8.3.4 已就绪：`windows10_vm_harness.ps1`（Hyper-V 全自动：无人值守安装 → 验收套件 → 检查点 → 高影响变更与回退 → 证据回传）、`long_path_content_verification.py`（7/7）、`dpi_user_assisted_evidence.ps1`（用户改真实缩放后一条命令取证）。
- G8.4 已完成：签名链路跑通（三个产物 Valid）、DPI 实测与能力探测、标签页裁切检查 4/4、Win10 21H2 镜像获取与校验脚本、harness 的 7 个真实缺陷修复。剩余仅需外部条件：**带 UEFI 引导记录的 Win10 镜像**（官方评估镜像无 El Torito EFI 条目，需 Windows SDK 的 `oscdimg.exe`）、**显示缩放可编程的机器**（真实 DPI）、**支持休眠与多卷的可丢弃虚拟机**、**受信任代码签名证书**。

## G8.4 — 修复实机缺陷（P2，进行中，负责人：应用开发端）
- 已完成：L4 实机验收套件 `tools/acceptance/l4_live_acceptance.py` 6/6 PASS，并据此修复三项真实缺陷——主窗口固定几何导致内容裁切、`LongPathsEnabled=0` 下 >260 字符路径全面失败、关闭窗口残留 Tcl 报错；新增 14 项回归测试，全量 541 passed / 4 skipped。
- 证据：`docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.md`、`docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.json`。
- 待完成：Windows 10 x64 构建、真实显示器 DPI 切换与多分辨率矩阵、普通用户账户安装、高影响系统治理真实变更（在可恢复测试环境逐项确认）。

## G9 — 正式发布候选（P2，负责人：发布负责端）
- 源码、构建产物、安装包、SHA-256、测试报告与版本说明齐全。
- Windows 10/11 关键验收通过后再形成正式发布候选。

阶段完成必须有对应证据；不得用 L1/L2 替代 L3/L4。