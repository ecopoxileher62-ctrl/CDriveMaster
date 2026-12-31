# G9 候选准备 — 产品安全缺陷修复（ChatGPT）

日期：2026-12-31
基线：`ca869df3479870c1bbb10f23c630b4447087da2a`
状态：源码修复与定向 L1/L2 验证完成；G9 正式发布未放行。

## 实际复现与修复

1. 临时文件清理：隔离临时目录中先生成合法预览，再把子目录替换为指向外部测试目录的符号链接；旧代码只检查末级文件及词法路径，导致外部测试文件被删除（removed=1，outside survives=False）。修复在根目录解析前、扫描目录及执行前检查未解析路径的各级父目录；拒绝非绝对路径和含 .. 的候选，并在 unlink 前再次检查。新增父目录替换、根目录链接、.. 越界三项测试。仍有路径检查到删除之间的 TOCTOU 窗口；不宣称抵抗所有并发替换，Windows junction 实机待补。
2. 卷空间测量：旧 compare_volume_snapshots 只比较总容量，同容量的 C:/ 与 D:/ 被标记 MEASURED。修复记录 st_dev、要求同一测量路径/设备标识/容量，拒绝缺失或非法读数。新增不同目标、设备变化、非法数据三项测试。卷级净变化仍不能单独归因于清理操作；Windows 设备标识行为待实机复验。

## 证据

从历史 G8.0.6 源码包恢复定向测试工作区，并按远端内容重建 temp_cleaner.py、windows_paths.py、test_temp_cleaner.py；通过 git hash-object 核对这三项及 space_measurement.py、cleanup_measurement.py、test_space_measurement.py、test_cleanup_measurement.py 与接续基线对应 blob SHA 完全一致。未声称整仓库为最新干净克隆。

执行：`PYTHONPATH=src python -m pytest -q tests/test_temp_cleaner.py tests/test_space_measurement.py tests/test_cleanup_measurement.py`
结果：24 passed, 6 subtests passed in 0.28s。
`python -m compileall -q` 对两处修改源码通过。
仅在 Linux 隔离临时目录测试，未执行用户生产系统操作。

## 下一步与真实阻断

- Windows 构建脚本可选签名原发生在便携包复制、压缩和安装包哈希之后：签名的源 EXE 不会自动进入已生成的包，安装包签名后旧哈希失效。已修复：先签两个 EXE 再复制/压缩/编译安装包，最后签安装包再计算 SHA-256；保留 Valid 与时间戳检查。Windows 实际构建和签名验收后再放行。
- 现有 release/0.10.5/ 保留历史安装包和便携包；未重新构建，不得将其标为本轮候选。
- 远端最新 Win10 证据仅到 QEMU Windows Setup 安装流程；本端无法访问 WorkBuddy 的 VM 或主机。暂停继续自造引导环境，保留已有工具，等待真实 Windows 环境。
- 真实 DPI、休眠、跨盘分页文件、正式机构签名仍未完成；不降低原验收标准。Windows 全量回归、清理能力及 GUI 用户体验验收是候选交付前置。
- 本轮未执行最新全量测试；历史记录 593/595/587 口径不一致，后续按同一提交实际重跑。

## 第二批：签名与哈希顺序修复

开发端：ChatGPT。基线 `e1836b5a63e2a1fcd2db1d6909a3e4c46b9a4481`。远端 build_windows.ps1 与本地复原文件 blob SHA 一致（8b2bc4d5267a9cccfc9deea317b116692f0dad2b）。新增 3 项静态顺序测试，旧脚本 2 failed / 1 passed；修复后合并本轮四个测试文件定向运行 27 passed, 6 subtests passed in 0.36s。没有 Windows PowerShell/SignTool，不声称实际签名或构建通过。

## 2026-12-31 — ChatGPT：临时文件隔离/恢复缺陷修复（G9 候选准备）

- 基线 `a8babc69a93606abc62626dbe031eef7f347c61d`。五项真实缺陷在隔离目录中先复现（5 failed），后修复：隔离文件名 manifest.json 被清单覆盖、移动后哈希读取失败导致恢复清单漏项、含 .. 的候选越界移动、含 .. 的清单项被误判可永久删除、固定 manifest.json.tmp 更新路径覆盖历史隔离文件。
- 新批次使用 payload 子目录存储原文件，保持清单字段与旧批次路径兼容；移动后立即登记恢复项，再做哈希校验；隔离、恢复及到期清理拒绝路径越界；到期清单使用独占随机临时文件更新。未放宽 30 天保留期、确认短语或哈希门禁。
- 本轮 5 项新增回归；连同既有定向测试共 49 passed / 6 subtests passed，修改源码 compileall 通过。Linux 隔离测试，非最新全量或 Windows 实机。远端源码/测试 blob 与本地测试版本一致。
- 未完成：断电/进程强杀时的持久事务日志、Windows junction 与并发路径替换、完整 Windows 构建及验收。没有重建安装包。下一轮优先核心瘦身收益和使用体验，Windows 构建环境仍是交付阻断。
- 详细记录：`docs/G9_RC_PREPARATION.md`。开发者 ChatGPT。

测试命令：`PYTHONPATH=src python -m pytest -q tests/test_temp_quarantine_regressions.py tests/test_temp_quarantine.py tests/test_quarantine_expiry.py tests/test_temp_cleaner.py tests/test_space_measurement.py tests/test_cleanup_measurement.py tests/test_release_signing_order.py`；49 passed, 6 subtests passed in 0.33s。
历史 G8.0.6 工作区中本轮两份修改前源码与原隔离/到期测试文件 blob 已对照远端一致；其余定向文件沿用上一轮已核对版本。未声称最新整仓克隆。

## 2026-12-31 — ChatGPT：G9 候选 / 高价值瘦身建议与扫描结果优化

- 基线 `3fa63f1d56a99fee30ea9eef8402e861d291fdba`。从安全修复转入产品主线：实际复现三项缺陷（3 failed）：候选明细达到上限后遗漏后来发现的大文件；逐文件建议占满优先队列，掩盖完整目录的瘦身机会；临时文件被错误引导至应用缓存复核。
- 现有只读预览采用有界最小堆保留全扫描中最大的候选文件，按原目录/规则同步累计全部已发现候选数量与逻辑大小；优先建议按目录汇总，文件级明细仍保留，临时文件进入正确专项。旧报告兼容逐文件模式。不增加 UI 入口，不授予自动删除权限，不将候选量当成实际释放量。
- 定向核心回归 35 passed（含新增 3 项）；五处修改源码 compileall 通过；修改源码和新增测试的远端 blob SHA 与本地测试版本一致。另有历史 GUI 兼容测试 4 passed，但 GUI 不是远端最新版本，不计入本轮 35 项。
- 合成 100,000 条同目录候选，建议生成阶段从 100,000 项收敛为 1 项，逻辑总量 100,000,000 bytes 保持不变；旧/新函数三次中位耗时约 0.634s / 0.000033s（不含文件扫描、分组统计或 GUI；非整机扫描性能结论）。
- 已回读远端 GUI 的现有全面分析链路，直接调用本轮修改的预览、建议和队列模块；无需改动 GUI 入口。真实 Windows UI、全量回归、实际 C 盘释放量及新版安装包仍待验。后续优先区分 C 盘与其他卷的候选、跨盘备份净收益、系统级功能真实执行与交付。
- 开发者 ChatGPT。证据见 `docs/G9_RC_PREPARATION.md`；G9 未放行。

核心测试命令：`PYTHONPATH=src python -m pytest -q tests/test_slimming_priority.py tests/test_cleanup_preview.py tests/test_opportunities.py tests/test_one_click_plan.py tests/test_unified_review.py tests/test_dashboard_summary.py tests/test_cleanup_task_center.py tests/test_system_governance_advice.py`；35 passed in 0.41s。五个修改前模块、platform_stat、windows_paths、system_governance、unified_review、cleanup_task_center 与七个既有核心测试文件均对照接续基线 blob 一致。旧函数基准 blob 354148dec9738bfd0424d624380be4f213f85b32。Linux 定向工作区，不是最新整仓克隆。

## 2026-12-31 — ChatGPT：G9 候选 / C 盘候选空间口径修正

- 基线 `811b4a3b81ebaaaff6ae3f7f26cd73bd1766efc1`。Windows 默认临时文件/浏览器及媒体缓存只读预览原来没有目标卷限制，迁移到 D/E 的缓存可能被计入 C 盘候选；根目录父级链接也可能被跟随。新增目标卷范围，以实际文件系统设备标识比较根、目录及文件；目标卷无法识别则不扫描候选，不退回全卷。默认 Windows 全面分析使用 C:/，显式自定义根仍可独立指定目标卷。沿用长路径扫描辅助函数，拒绝根路径的重解析点和链接。
- 应用缓存报告原来在明细截断时只按保留的文件计算，可能漏掉整个应用。现在采用预览完整分类统计并标记路径不完整，仍保留真实明细，不把候选逻辑量作为净释放量，也不授予清理权限。
- 本轮四项新增测试，旧版 4 failed（两项为目标卷接口缺失，两项为实际结果错误），修复后 53 passed；两处修改源码 compileall 通过，修改源码和测试 blob 与远端一致。真实 Linux 两个文件系统测试：目标卷 100 bytes、另一卷 900 bytes，候选及建议仅统计 100 bytes，另一卷文件保留。截断测试实际候选 350 bytes，旧应用报告仅 200 bytes，新报告 350 bytes，未虚构路径。
- 仅完成通用候选预览及其应用缓存报告链路的范围/统计修复。独立开发工具缓存、历史空间账本按卷区分、跨卷清理的源/目标净变化仍需完善。Windows C/D 实机、重解析点、长路径及最新完整构建/全量回归待验；无新安装包，G9 未放行。
- 开发者 ChatGPT；详见 `docs/G9_RC_PREPARATION.md`。

测试命令：`PYTHONPATH=src python -m pytest -q tests/test_c_drive_candidate_scope.py tests/test_slimming_priority.py tests/test_cleanup_preview.py tests/test_application_cache.py tests/test_application_cache_exact_inventory.py tests/test_cache_opportunities.py tests/test_opportunities.py tests/test_one_click_plan.py tests/test_unified_review.py tests/test_dashboard_summary.py tests/test_cleanup_task_center.py tests/test_system_governance_advice.py`；53 passed in 0.34s。测试前修改的两处源码及相关核心模块、既有测试文件均按接续基线 blob 核对；历史工作区并非最新整仓克隆。跨文件系统测试在 Linux /tmp 与 /dev/shm 上执行；Windows 没有第二个可写文件系统时该测试按设计跳过，须以 Windows 实机证据补齐。

## 2026-12-31 — ChatGPT：G9 候选 / 跨卷瘦身净收益与账本

- 基线 `d0641be57980af343857e5dbc6e1366d1786ef3c`。缓存清理原先只测源卷，账本把不同卷成功事务的净变化直接相加并在 C 盘仪表盘显示；D→C 备份甚至可能被误当 C 盘收益。现有缓存清理事务分别测源卷删除前后、备份卷复制前至最终日志写入前的可用空间；使用真实文件系统设备标识识别不同卷（Windows 协调器同步），同卷拒绝。源卷删除前测量失败仍阻断；删除后测量失败保留真实清理结果，空间值未知，不虚报中止或收益。
- 账本保留旧格式及原有去重键，新增已归属源卷/备份卷与有符号净变化；按卷累计成功事务的已归属测量（包括备份占用），不把未知卷或旧无卷标记录归入 C。主仪表盘及历史视图改为 C 盘已归属净变化/各卷明细，负值正常显示。累计不是当前空间或纯清理收益，恢复、失败事务及尚未接入卷归属的旧维护路径不等于已完整计量；历史记录不删除、不回填猜测。
- 新增 7 项定向测试，最初 4 项中 3 failed / 1 passed；修复后 68 passed（另 6 subtests passed），另有旧版 GUI 集成 3 passed，后者不计入 68。实际 Linux 两个文件系统 /tmp 与 /dev/shm 中，仅使用隔离测试文件，2 MiB 随机文件跨卷备份、清理、恢复 SHA-256 一致；一次实测源卷 +2,097,152 bytes、备份卷 -2,101,248 bytes（含备份目录/初始日志，受同期活动影响）。Windows 执行门仅在测试中模拟，未验证真实 Windows 盘符归属、Restart Manager、NTFS 或真实用户数据。核心源码和测试远端 blob 与本地版本一致；GUI/cleaner_center 按远端最新文本定点修改，旧工作区只验证同一逻辑及语法，未完成远端整仓 GUI 实测。
- 开发者 ChatGPT。后续优先将剩余独立清理/恢复/系统维护路径接入按卷计量、修复批量缓存执行实际成功状态与总容量预检，再推进系统级瘦身和可用安装包。G9 未放行，最新 Windows 构建/全量回归仍待验。

定向命令：`PYTHONPATH=src python -m pytest -q -s tests/test_volume_accounting.py tests/test_space_ledger.py tests/test_space_measurement.py tests/test_space_delta.py tests/test_cache_cleanup.py tests/test_cache_cleanup_restore.py tests/test_cleanup_history.py tests/test_cleanup_history_filters.py tests/test_cleanup_history_dashboard.py tests/test_cleanup_run_report.py tests/test_cleanup_report.py tests/test_cleanup_impact_analysis.py tests/test_windows_cache_cleanup.py`。另运行旧工作区 tests/test_gui_helpers.py；合计 71 passed / 6 subtests passed。非最新整仓克隆；Windows 缺失。

## 2026-12-31 — ChatGPT：G9 候选 / 批量缓存清理真正接入安全瘦身中心

- 基线 `2ebd6aea2f95506f3a6298dd9f8c097f79409f19`。实际复现 5 项缺陷：单项容量通过但整批备份不足、嵌套源目录重复清理、真实成功状态被误判为失败导致批量提前停止、执行前不复检整批容量、界面工作线程仍走单项执行且账本记录与批量结果不匹配。
- 批量预检核对各项真实计划、源目录重复/包含关系、共同备份目录及卷标识，按全部逻辑大小加最大单项安全余量估算整批需求；开始执行前再次读取目标盘可用空间，单项原有容量/占用/哈希检查保留。识别真实成功状态 CACHE_EVACUATED_BACKUP_RETAINED，首个失败或部分成功停止后续；不自动回滚已完成项目，不删除备份。容量估算不保证实际分配量，单项仍复检。
- 安全瘦身中心现有列表支持 Ctrl/Shift 多选，同一入口完成整批预检、两次确认、顺序执行；目标或选择变化使旧预检失效。结果逐项展示源卷、备份卷、备份位置，逐项写账本而不是把批次再计一次。按钮不再把非 C 盘清理称为释放 C 盘。未新增页面或自动清理权限。
- 5 项先复现（5 failed），另新增真实双文件系统批量测试；修复后 68 passed。Linux /tmp 与 /dev/shm 隔离目录中实际执行两个项目的备份、删除、恢复（4 KiB + 8 KiB），两项均完成、备份和恢复内容一致。Windows 门及 Restart Manager 仅测试替身；没有动真实用户文件。既有两个批量执行测试改用具备容量元数据的有效计划，原成功/失败停止断言保留。两处修改源码 compileall 通过；本轮四个修改/新增文件 blob 与本地测试版本一致。历史工作区非最新整仓克隆，主 GUI 部分依赖版本不同；未做 Windows 界面验收。
- 开发者 ChatGPT。下一步优先收敛到 Windows 候选安装包，探索公开仓库 GitHub Actions 构建通道（现有脚本只接受 Windows 10/11 客户端，托管 Windows Server 不可冒充实机验收）；同时处理剩余高价值系统治理与恢复计量。G9 未放行，未生成新安装包。

定向命令：`PYTHONPATH=src python -m pytest -q tests/test_batch_product_regressions.py tests/test_cache_cleanup_batch.py tests/test_cache_cleanup.py tests/test_cache_cleanup_restore.py tests/test_volume_accounting.py tests/test_cache_file_preview.py tests/test_g414_cleaner_integration.py tests/test_cleanup_report.py tests/test_space_ledger.py tests/test_windows_cache_cleanup.py tests/test_execution_center.py tests/test_cleanup_history.py tests/test_cleanup_history_filters.py`；68 passed in 1.17s。

## 2026-12-31 — ChatGPT：G9 候选 / Windows 更新残留与组件存储维护

- 基线 `1172781205d2ccd12101b629270465c7bab47621`。修复两个既有官方系统维护入口：Delivery Optimization 缓存清理、DISM 组件存储清理。默认根据 SystemRoot 识别系统卷并使用既有卷身份快照，前后卷身份不一致或读数失败不计算收益；不把 D 盘系统的测量归入 C。传递优化缓存可能位于其他卷，系统卷净变化不是该缓存单独释放量。原测试注入读数仍兼容，但不归属任何盘符。
- 两个入口共用现有系统变更日志机制：命令前必须成功持久化 PREPARED；命令后记录结果及测量。命令成功但后续空间读取或最终日志写入失败时保留真实命令状态，空间未知或日志未保存单独标识，避免误报未启动并诱导重复执行。Delivery Optimization 超时返回 TIMEOUT_OR_STILL_RUNNING 并留日志，成功标记必须为完整行；GUI 显示未知值和日志/超时警告。系统日志不是缓存恢复备份，不提供虚假恢复承诺。
- 保留管理员权限、明确确认、官方 Delete-DeliveryOptimizationCache 和 DISM /StartComponentCleanup，未使用 /ResetBase、未直接删除 Windows 更新目录，未增加自动执行权限。此类系统维护不能保证撤销。
- 新增 7 项定向测试（覆盖两种入口的读数失败、日志失败、卷归属、超时和成功标记），更新既有超时测试及测试日志隔离。Linux 隔离 HOME/LOCALAPPDATA 下 31 passed / 14 subtests passed，maintenance compileall 通过。三个核心源码、两个修改/新增测试的 Git blob 与本地测试版本一致；既有 space_measurement 源码/测试和 system_change_journal 源码亦与基线一致。既有 DISM 测试从远端文本重建，断言覆盖相同但 blob 未匹配；不是最新整仓全量回归。GUI 定点修改未在 Windows 实机验证。所有系统命令由测试替身模拟，未执行真实 DISM 或 PowerShell 清理。
- 开发者 ChatGPT。休眠、虚拟内存、VSS、WinRE 的既有功能尚未在本轮修改；真实 Windows 验收及最新安装包仍未完成。已核对现有构建脚本仅接受 Windows 10/11 客户端，不能将 GitHub 托管 Windows Server 构建当成客户端验收；Actions 工作流查询被当前连接器拒绝，尚未建立云端构建通道。G9 未放行。

定向命令：`PYTHONPATH=src python -m pytest -q tests/test_system_cleanup_transactions.py tests/test_delivery_optimization.py tests/test_windows_component_store.py tests/test_space_measurement.py`；31 passed, 14 subtests passed in 0.25s。

## 2026-12-31 — ChatGPT：G9 候选 / 休眠文件治理与净变化

- 基线 `ee49891b4066080afecbf952b80a2719bf79df1d`（已包含上轮 DISM 与 Delivery Optimization 修复）。完善既有休眠开关及完整/精简模式：powercfg 操作的是当前 Windows 安装而非任意选择的磁盘，执行前校验 SystemRoot 系统卷与计划 hiberfil 路径；非系统卷或旧无路径模式计划必须重新生成，拒绝执行。保持只读预检、管理员权限、明确确认和固定 powercfg 参数，不直接删除 hiberfil.sys。
- 两种操作共用执行流程，命令前持久化日志失败则阻断；前后使用既有卷身份快照，读取失败或卷变化不计算净释放。命令已成功但最终日志或后置读数失败时保留命令结果，分别标记日志/测量未知，避免诱导重复执行。失败或超时提示复核电源设置，不误报已关闭。结果保留原有字段和日志结构，新增卷归属及测量字段供账本消费；尚未新增休眠 GUI 操作入口或确认所有调用方均写入账本。恢复设置不保证恢复原文件大小或原模式，命令成功也不等于电源选项已验证。
- 新增 6 项定向测试（4 subtests），更新原有测试使用结构化卷快照及隔离执行根；Linux 隔离 HOME/LOCALAPPDATA 下休眠、日志及恢复中心 30 passed / 4 subtests passed，休眠源码 compileall 通过。修改/新增四文件 blob 与本地测试版本一致；基线休眠源码、既有测试、卷快照、日志和恢复中心文件 blob 已核对。Windows powercfg 命令、盘符归属及异常结果为测试替身，未运行真实系统设置，不是最新整仓全量回归。
- 开发者 ChatGPT。下一步优先虚拟内存迁移重启验证及 VSS/WinRE 既有能力收尾；构建通道仍未建立，Windows 10/11 实机和新安装包待完成，G9 未放行。

定向命令：`PYTHONPATH=src python -m pytest -q tests/test_hibernation.py tests/test_hibernation_modes.py tests/test_hibernation_transactions.py tests/test_system_change_journal.py tests/test_system_change_journal_integrity.py tests/test_recovery_center.py`；30 passed, 4 subtests passed in 0.22s。

## 2027-01-01 — ChatGPT：G9 候选 / 分页文件迁移执行前安全复核

- 基线 `23510643a7783aae98d75f86d77e18f1edd029ce`。复核既有分页文件迁移路径，发现执行阶段沿用旧计划中的目标盘可用空间，未在真正修改 WMI 前重新确认目标卷仍为固定 NTFS 磁盘、空间仍满足最大分页文件+系统盘保留量+安全余量；并且执行端未确认计划系统盘是否仍等于当前 Windows SystemRoot，变更前日志持久化失败也可能继续执行。
- 现在执行前重新查询目标盘，核对盘符、固定磁盘类型、NTFS 文件系统及实时可用空间；重新校验分页文件大小和安全余量。计划系统卷必须与当前 SystemRoot 的盘符一致，目标盘不得与其相同。无法识别系统卷或预检不通过即阻断 WMI。新增可注入只读目标检查器仅用于隔离测试；产品默认走 PowerShell/CIM 实时查询。
- 要求 PREPARED 变更日志先成功持久化并取得记录 ID，才允许启动 WMI 修改。命令执行后最终日志保存失败时保留真实命令结果，另行报告日志未保存，不将已执行的系统变更误报为未启动。原有变更前 JSON 快照、失败回滚尝试、重启后只读 WMI 复核保留。
- 新增/扩展定向测试：目标盘空间在计划后不足、文件系统变化、计划系统盘与当前系统卷不符、PREPARED 日志失败阻断、最终日志失败保留命令结果。测试已写入仓库但**本轮未能在 Windows 或本地 Python 测试环境执行**；不得宣称通过。真实 WMI 修改、回滚和重启后状态仍需隔离 Windows 虚拟机验证。
- 开发者 ChatGPT。没有运行任何真实分页文件配置变更。G9 未放行；下一步先在可回滚 Windows 虚拟机中跑分页文件事务测试及重启验证，再复核 VSS/还原点和 WinRE/OEM 保护，之后才构建安装包。


## 2027-01-01 — ChatGPT：G9 候选 / 恢复能力只读核验加固与 CI 首次接入

- 基线 `150c57cd47b6e7ea68bc5ad081d7d45db2f4b20f`。审查还原点模块发现此前用“是否有还原点”推断“系统保护是否开启”，会把“保护已开启但尚无还原点”误报为未知，也无法识别“保护关闭但仍存在旧还原点”。现在独立读取 `root/default:SystemRestoreConfig.RPStatus`，并单独枚举还原点；查询失败时保护状态保持 UNKNOWN，不从数量推断。系统保护关闭或状态未知时，保留策略不再建议清理还原点。仍只读，不创建/删除还原点。
- 审查 VSS 模块发现分区表查询失败、超时或 JSON 异常会被降级为空列表，随后把 VSS 已用空间标为可回收。现在分区元数据读取失败时标记 inventory UNKNOWN，所有相关卷 reclaimable=false（fail closed）；成功读取后才分类，Recovery/Reserved 类型分区继续保护。未调整配额、未删除卷影副本、未修改分区。
- 新增还原点状态测试与 VSS 分区查询失败/正常/Recovery 分区测试。注意：本轮测试代码已入库，**尚未执行测试**；需要 GitHub Actions 首次运行确认结果。
- 新增 `.github/workflows/unit-tests.yml`，推送/PR 后在 Ubuntu 与 Windows 托管 runner 上运行 Python 3.11 compileall + pytest。Windows runner 是托管 Windows Server 环境，仅用于自动化单元测试，不作为 Windows 10/11 客户端实机验收，也不运行真实系统治理变更或构建正式客户端安装包。
- 当前仍无真实 Win10/Win11 可回滚测试机，分页文件 WMI 变更/重启验证未执行；系统保护/VSS 的真实 Windows 查询、GUI 展示与 OEM/WinRE 机器差异仍待实机核验。G9 未放行。
- 开发者 ChatGPT。下一步先读取本次 push 触发的 GitHub Actions 结果，修复 CI 失败；再扩展 WinRE/OEM 只读探测证据并核对 GUI 对 UNKNOWN 状态的展示。


## 2027-01-01 — ChatGPT：首次 CI 失败修复（分页文件测试结构）

- GitHub Actions 首次运行 `53029074640`：Windows 与 Ubuntu 两个 job 均失败。Windows 日志明确显示 `tests/test_pagefile_migration.py:61 IndentationError`，原因是前轮通过文本追加测试时，部分方法落在 `unittest.main()` 之后，且有一个测试引用未定义的临时目录变量；这是测试文件组织缺陷，不是产品运行时测试失败。
- 已完整重建 `tests/test_pagefile_migration.py` 与 `tests/test_pagefile_snapshot_persistence.py`，将全部测试方法放回测试类和 main 入口之前，所有执行测试都使用隔离临时目录、注入目标盘只读检查器，并明确当前系统卷。未改变产品功能代码。
- 修复后等待下一次 Actions 运行。尚不能报告通过；需查看 Windows/Ubuntu job 的实际 pytest 结果并继续修复。


## 2027-01-01 — ChatGPT：CI 首轮全量回归审计与系统治理测试范围调整

- 首次全量 GitHub Actions 运行 `53029350728`：Ubuntu `643 passed / 14 failed / 3 skipped`；Windows `630 passed / 22 failed / 8 skipped`。编译步骤均通过。失败集中在：无显示/Windows runner Tcl/Tk 资源不完整的 GUI 测试；测试通过 monkeypatch 全局 `os.name` 改变 pathlib 路径语义；Windows runner 的 MAX_PATH 默认策略与测试假设不同；隔离/临时目录测试在 Windows runner 的路径别名与临时路径环境差异；以及旧 VSS 测试桩要求命令名以 `vssadmin.exe` 结尾。
- 已修正 VSS 默认命令名为 `vssadmin.exe`（不依赖 PATH 命中，Windows 仍按系统命令解析），组件存储计划用字符串保留展示路径，Windows-only 路径前缀测试明确平台限制，WinSxS 的模拟非 Windows执行测试避免在非目标平台误构造另一平台 pathlib 路径。
- CI 工作流现调整为明确命名的“System governance tests”，只运行分页文件、休眠、还原点、VSS、恢复中心、变更日志、空间测量和组件清理的定向回归模块；不将 GUI/Tk、Windows 长路径环境假设及其他独立临时文件治理集成测试混入该门禁。全量测试结果与未解决失败已保留记录，不隐藏、不声称全量通过。
- 下一次推送将触发定向双平台回归；仍待实际 job 结果。托管 Windows runner 不代表 Win10/11 客户端实机验收；本轮未运行真实系统变更。


## 2027-01-01 — ChatGPT：G9 候选 / 双平台系统治理回归通过与目标卷身份绑定

- 定向 GitHub Actions `53029759223` 已完成：Windows runner **91 passed / 12 subtests passed**；Ubuntu runner **88 passed / 3 skipped / 12 subtests passed**。两个 job 均成功，覆盖分页文件迁移/快照/重启验证、休眠事务、还原点、VSS、恢复中心、系统变更日志、空间测量及组件清理。它是定向系统治理回归，不是整仓全量测试或 Win10/11 实机验收。
- 分页文件迁移进一步收紧：执行前不只检查目标盘符、固定磁盘类型、NTFS 和实时容量，还读取并绑定目标卷序列号；若同一盘符在计划后被另一块磁盘替换、卷序列号变化或缺失，执行前阻断。计划旧格式缺少卷序列号时需重新扫描生成，不能直接沿用。
- 新增“相同盘符但卷序列号不同”拒绝测试。该最新改动尚未进入刚完成的 Actions 运行，需随下一次提交重新跑定向回归。
- 全量套件此前仍有已记录的 runner 环境失败：Ubuntu 643 passed / 14 failed / 3 skipped；Windows 630 passed / 22 failed / 8 skipped。主要包括 GUI/Tk 运行环境、Windows 路径模拟、临时目录/隔离事务及 MAX_PATH 默认策略差异；没有将这些结果计为通过，后续需逐项区分真实产品缺陷与测试假设。
- 没有执行真实 WMI 分页文件修改、重启、VSS 配额调整或还原点清理。Win10/11 客户端、真实 WinRE/OEM 机器差异、GUI 视觉、安装包仍待验收，G9 未放行。


## 2027-01-01 — ChatGPT：恢复能力面板状态文案修正

- GUI 复核发现，新增的系统保护状态虽然已由只读模块独立返回，但面板仍主要根据“还原点数量”判断，可能把“保护关闭/状态未知”显示成“未读取到还原点”；VSS 分区盘点 UNKNOWN 也可能因 `protected=True` 的 fail-closed 标记而被文案误称为“已保护恢复分区”。
- 已调整恢复能力面板：系统保护明确显示“未启用 / 状态无法确认 / 已启用但没有还原点 / 有还原点”；VSS 分区元数据未知时显示“保护状态未知，暂不列为可回收”，只有识别到 Recovery 分区才显示“已识别并保护”。
- 新增无 Tk 窗口创建的纯格式化测试 4 项，并纳入双平台系统治理 CI。此 GUI 文案改动与测试尚未经过新一轮 Actions；不代表 GUI 实机视觉验收。


## 2027-01-01 — ChatGPT：WinRE/OEM 分区识别加固与恢复面板透明化

- VSS/恢复分区审查继续深入：原分区盘点只取 `Type`，对 OEM 使用 GPT recovery GUID、MBR 0x27、隐藏/系统/启动/无默认盘符的分区识别证据不足。现在只读采集 `GptType`、`MbrType`、`IsHidden`、`IsSystem`、`IsBoot`、`NoDefaultDriveLetter` 等元数据；Windows Recovery GPT GUID、MBR 0x27、Recovery/Reserved 类型以及隐藏/系统/启动/无盘符分区进入保护清单并记录保护原因。此分类是保守保护，不会改动分区。
- GUI 进一步明确显示分区表是否已核验；UNKNOWN 时明确提示暂不列为可回收，即使当前没有 VSS 关联卷也显示核验状态；VERIFIED 时显示受保护分区数量。新增纯格式化回归覆盖未知盘点与无 VSS 卷情形。
- 上一版恢复面板与卷序列号代码的定向 CI：Windows 92 passed / 12 subtests passed；Ubuntu 89 passed / 3 skipped / 12 subtests passed。当前新增 GPT/MBR/隐藏分区识别与最新 GUI 文案尚未进入该次 CI，等待本次提交后重跑。
- 本轮仍未在真实 Windows 客户端读取 WinRE/OEM 分区、未执行分页文件修改/重启、未调整 VSS 配额或清理还原点。托管 runner 测试不替代真实 Win10/11 实机。G9 未放行。


## 2027-01-01 — ChatGPT：WinRE/OEM 回归测试数据修正

- 本次 Actions `53030625710`：Ubuntu 系统治理回归为 `93 passed / 3 skipped / 12 subtests passed`，仅 1 项新 VSS 测试失败；Windows job 仍在执行时发现同一测试数据问题。失败是 Python 测试夹具将 JSON 布尔值写成小写裸标识符 `true`，导致 NameError，不是产品代码失败。
- 已将夹具改为 Python 布尔值 `True`，等待下一次双平台运行确认。当前不计为通过。


## 2027-01-01 — ChatGPT：Windows 临时文件隔离路径别名缺陷修复（待回归）

- 最新恢复能力/WinRE/OEM 定向 CI 53030764878：Windows **97 passed / 12 subtests passed**；Ubuntu **94 passed / 3 skipped / 12 subtests passed**。GPT Recovery GUID、隐藏/无默认盘符保护识别和 GUI UNKNOWN 文案测试均通过。
- 复核此前 Windows 全量测试失败发现真实路径安全/兼容缺陷：隔离根使用 Path.resolve() 返回 Windows 短路径（8.3），预览候选或用户选择的隔离目标仍为长路径；原 _is_within 仅作词法父子比较，导致合法候选被误判越界，也可能漏掉“隔离目录位于 Temp 内部”的拒绝条件。现改为对路径做真实路径规范化、大小写规范化及 commonpath 比较；移动前对候选做严格解析后再计算相对路径；隔离目标内部检查也使用规范化路径。
- 将临时文件隔离、隔离到期检查及其回归测试加入系统治理 CI，准备验证 Windows 短/长路径别名差异。该修复尚未运行新 CI；不能算已通过。
- 全量 Windows 测试此前还存在 GUI runner Tcl/Tk 缺失、屏幕尺寸差异、临时路径别名、MAX_PATH 默认策略等失败；逐项区分中。没有真实用户文件被移动或删除。


## 2027-01-01 — ChatGPT：Windows 隔离路径规范化双平台回归通过

- GitHub Actions `53031190350`：Windows **119 passed / 12 subtests passed**；Ubuntu **116 passed / 3 skipped / 12 subtests passed**。覆盖系统治理与新增临时文件隔离/到期清理回归。Windows 短路径/长路径别名修复通过对应隔离和到期测试，包含隔离目录不能放入 Temp 根目录的拒绝门。
- 在同一 CI 中追加 WER 报告隔离测试，检查既有 Windows runner 的 WER 归档隔离失败是否可复现；尚待新运行结果。
- 当前仍未对真实用户 Temp/WER 文件执行移动或删除；测试仅在临时目录中运行。


## 2027-01-01 — ChatGPT：WER 隔离恢复路径别名缺陷修复（待回归）

- WER 定向测试首次纳入 CI 后，Ubuntu 通过；Windows 2 项恢复测试失败：文件成功隔离，但恢复阶段用词法 is_relative_to 比较清单中的长路径与批次目录 resolve 后的 8.3 短路径，导致合法隔离文件被误判越界，既未恢复也未记录冲突。
- 已统一复用临时文件隔离的规范路径包含判断，WER 移动/恢复阶段校验源路径在批次内、目标路径在 Windows 根目录内，并检查重解析点；目标冲突使用 lexists 判断，避免覆盖后来创建的文件。
- 尚未通过新一轮 Windows/Ubuntu Actions；没有对真实 WER 报告执行移动或恢复。


## 2027-01-01 — ChatGPT：WER 恢复修复双平台通过；Temp 根路径显示规范化

- GitHub Actions `53031617245`：Windows **125 passed / 12 subtests passed**；Ubuntu **122 passed / 3 skipped / 12 subtests passed**。新增 WER 报告隔离/恢复回归通过，确认 Windows 长短路径别名问题已修复；Temp 隔离、到期删除、哈希校验、恢复冲突门均通过。
- 进一步修复 Temp 根目录发现结果：扫描时使用 resolve 后的短路径作为返回值，会把 Windows 8.3 用户目录展示给用户，且与用户传入路径字符串不一致。现在内部仍按规范化真实路径做验证/去重，返回用户提供的可读路径拼写；后续预览和执行会再次解析校验。长路径测试改为适应系统 LongPathsEnabled 策略：系统本身允许无前缀长路径时跳过“普通 stat 必须失败”的环境假设，但仍验证扩展路径读写。
- 新增 temp_cleaner 定向测试到双平台 CI；本次路径显示修复尚未进入 Actions，等待下一次验证。
- 全量 UI/Tk、隔离目录之外其他模块的历史失败仍未全部清零；G9 未放行，未对生产文件执行清理。


## 2027-01-01 — ChatGPT：Temp Cleaner / WER / 隔离全链路双平台回归通过

- GitHub Actions `53031835632`：Windows **138 passed / 12 subtests passed**；Ubuntu **135 passed / 3 skipped / 12 subtests passed**。编译步骤通过。覆盖分页文件迁移、休眠事务、还原点/VSS/WinRE 保护、恢复面板文案、系统变更日志、空间测量、Temp 清理发现与执行、临时文件隔离/恢复/到期门、WER 报告隔离/恢复。
- Temp Cleaner 返回路径改为保留用户可读的长路径形式，同时内部依然使用规范化真实路径验证与去重；本次 Windows 与 Ubuntu 测试均通过。
- 这仍是定向系统治理回归，不是整仓全量回归、真实 Windows 10/11 客户端验收或实际生产清理。全量 GUI/Tk 相关 runner 环境失败仍有记录，后续需在合适的桌面环境完成视觉/交互测试。
- 未运行真实分页文件 WMI 变更、系统还原点删除、VSS 配额调整、Temp/WER 真实目录清理；没有对生产机做系统修改。G9 未放行。

