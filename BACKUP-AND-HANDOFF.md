# C Drive Master — 备份与跨端交接状态

## 2027-01-01 — ChatGPT：G9 候选 / 分页文件迁移执行前安全复核

- 基线 `23510643a7783aae98d75f86d77e18f1edd029ce`。复核既有分页文件迁移路径，发现执行阶段沿用旧计划中的目标盘可用空间，未在真正修改 WMI 前重新确认目标卷仍为固定 NTFS 磁盘、空间仍满足最大分页文件+系统盘保留量+安全余量；并且执行端未确认计划系统盘是否仍等于当前 Windows SystemRoot，变更前日志持久化失败也可能继续执行。
- 现在执行前重新查询目标盘，核对盘符、固定磁盘类型、NTFS 文件系统及实时可用空间；重新校验分页文件大小和安全余量。计划系统卷必须与当前 SystemRoot 的盘符一致，目标盘不得与其相同。无法识别系统卷或预检不通过即阻断 WMI。新增可注入只读目标检查器仅用于隔离测试；产品默认走 PowerShell/CIM 实时查询。
- 要求 PREPARED 变更日志先成功持久化并取得记录 ID，才允许启动 WMI 修改。命令执行后最终日志保存失败时保留真实命令结果，另行报告日志未保存，不将已执行的系统变更误报为未启动。原有变更前 JSON 快照、失败回滚尝试、重启后只读 WMI 复核保留。
- 新增/扩展定向测试：目标盘空间在计划后不足、文件系统变化、计划系统盘与当前系统卷不符、PREPARED 日志失败阻断、最终日志失败保留命令结果。测试已写入仓库但**本轮未能在 Windows 或本地 Python 测试环境执行**；不得宣称通过。真实 WMI 修改、回滚和重启后状态仍需隔离 Windows 虚拟机验证。
- 开发者 ChatGPT。没有运行任何真实分页文件配置变更。G9 未放行；下一步先在可回滚 Windows 虚拟机中跑分页文件事务测试及重启验证，再复核 VSS/还原点和 WinRE/OEM 保护，之后才构建安装包。


## 2026-12-31 — ChatGPT：G9 候选 / 休眠文件治理与净变化

- 基线 `ee49891b4066080afecbf952b80a2719bf79df1d`（已包含上轮 DISM 与 Delivery Optimization 修复）。完善既有休眠开关及完整/精简模式：powercfg 操作的是当前 Windows 安装而非任意选择的磁盘，执行前校验 SystemRoot 系统卷与计划 hiberfil 路径；非系统卷或旧无路径模式计划必须重新生成，拒绝执行。保持只读预检、管理员权限、明确确认和固定 powercfg 参数，不直接删除 hiberfil.sys。
- 两种操作共用执行流程，命令前持久化日志失败则阻断；前后使用既有卷身份快照，读取失败或卷变化不计算净释放。命令已成功但最终日志或后置读数失败时保留命令结果，分别标记日志/测量未知，避免诱导重复执行。失败或超时提示复核电源设置，不误报已关闭。结果保留原有字段和日志结构，新增卷归属及测量字段供账本消费；尚未新增休眠 GUI 操作入口或确认所有调用方均写入账本。恢复设置不保证恢复原文件大小或原模式，命令成功也不等于电源选项已验证。
- 新增 6 项定向测试（4 subtests），更新原有测试使用结构化卷快照及隔离执行根；Linux 隔离 HOME/LOCALAPPDATA 下休眠、日志及恢复中心 30 passed / 4 subtests passed，休眠源码 compileall 通过。修改/新增四文件 blob 与本地测试版本一致；基线休眠源码、既有测试、卷快照、日志和恢复中心文件 blob 已核对。Windows powercfg 命令、盘符归属及异常结果为测试替身，未运行真实系统设置，不是最新整仓全量回归。
- 开发者 ChatGPT。下一步优先虚拟内存迁移重启验证及 VSS/WinRE 既有能力收尾；构建通道仍未建立，Windows 10/11 实机和新安装包待完成，G9 未放行。


## 2026-12-31 — ChatGPT：G9 候选 / Windows 更新残留与组件存储维护

- 基线 `1172781205d2ccd12101b629270465c7bab47621`。修复两个既有官方系统维护入口：Delivery Optimization 缓存清理、DISM 组件存储清理。默认根据 SystemRoot 识别系统卷并使用既有卷身份快照，前后卷身份不一致或读数失败不计算收益；不把 D 盘系统的测量归入 C。传递优化缓存可能位于其他卷，系统卷净变化不是该缓存单独释放量。原测试注入读数仍兼容，但不归属任何盘符。
- 两个入口共用现有系统变更日志机制：命令前必须成功持久化 PREPARED；命令后记录结果及测量。命令成功但后续空间读取或最终日志写入失败时保留真实命令状态，空间未知或日志未保存单独标识，避免误报未启动并诱导重复执行。Delivery Optimization 超时返回 TIMEOUT_OR_STILL_RUNNING 并留日志，成功标记必须为完整行；GUI 显示未知值和日志/超时警告。系统日志不是缓存恢复备份，不提供虚假恢复承诺。
- 保留管理员权限、明确确认、官方 Delete-DeliveryOptimizationCache 和 DISM /StartComponentCleanup，未使用 /ResetBase、未直接删除 Windows 更新目录，未增加自动执行权限。此类系统维护不能保证撤销。
- 新增 7 项定向测试（覆盖两种入口的读数失败、日志失败、卷归属、超时和成功标记），更新既有超时测试及测试日志隔离。Linux 隔离 HOME/LOCALAPPDATA 下 31 passed / 14 subtests passed，maintenance compileall 通过。三个核心源码、两个修改/新增测试的 Git blob 与本地测试版本一致；既有 space_measurement 源码/测试和 system_change_journal 源码亦与基线一致。既有 DISM 测试从远端文本重建，断言覆盖相同但 blob 未匹配；不是最新整仓全量回归。GUI 定点修改未在 Windows 实机验证。所有系统命令由测试替身模拟，未执行真实 DISM 或 PowerShell 清理。
- 开发者 ChatGPT。休眠、虚拟内存、VSS、WinRE 的既有功能尚未在本轮修改；真实 Windows 验收及最新安装包仍未完成。已核对现有构建脚本仅接受 Windows 10/11 客户端，不能将 GitHub 托管 Windows Server 构建当成客户端验收；Actions 工作流查询被当前连接器拒绝，尚未建立云端构建通道。G9 未放行。


## 2026-12-31 — ChatGPT：G9 候选 / 批量缓存清理真正接入安全瘦身中心

- 基线 `2ebd6aea2f95506f3a6298dd9f8c097f79409f19`。实际复现 5 项缺陷：单项容量通过但整批备份不足、嵌套源目录重复清理、真实成功状态被误判为失败导致批量提前停止、执行前不复检整批容量、界面工作线程仍走单项执行且账本记录与批量结果不匹配。
- 批量预检核对各项真实计划、源目录重复/包含关系、共同备份目录及卷标识，按全部逻辑大小加最大单项安全余量估算整批需求；开始执行前再次读取目标盘可用空间，单项原有容量/占用/哈希检查保留。识别真实成功状态 CACHE_EVACUATED_BACKUP_RETAINED，首个失败或部分成功停止后续；不自动回滚已完成项目，不删除备份。容量估算不保证实际分配量，单项仍复检。
- 安全瘦身中心现有列表支持 Ctrl/Shift 多选，同一入口完成整批预检、两次确认、顺序执行；目标或选择变化使旧预检失效。结果逐项展示源卷、备份卷、备份位置，逐项写账本而不是把批次再计一次。按钮不再把非 C 盘清理称为释放 C 盘。未新增页面或自动清理权限。
- 5 项先复现（5 failed），另新增真实双文件系统批量测试；修复后 68 passed。Linux /tmp 与 /dev/shm 隔离目录中实际执行两个项目的备份、删除、恢复（4 KiB + 8 KiB），两项均完成、备份和恢复内容一致。Windows 门及 Restart Manager 仅测试替身；没有动真实用户文件。既有两个批量执行测试改用具备容量元数据的有效计划，原成功/失败停止断言保留。两处修改源码 compileall 通过；本轮四个修改/新增文件 blob 与本地测试版本一致。历史工作区非最新整仓克隆，主 GUI 部分依赖版本不同；未做 Windows 界面验收。
- 开发者 ChatGPT。下一步优先收敛到 Windows 候选安装包，探索公开仓库 GitHub Actions 构建通道（现有脚本只接受 Windows 10/11 客户端，托管 Windows Server 不可冒充实机验收）；同时处理剩余高价值系统治理与恢复计量。G9 未放行，未生成新安装包。


## 2026-12-31 — ChatGPT：G9 候选 / 跨卷瘦身净收益与账本

- 基线 `d0641be57980af343857e5dbc6e1366d1786ef3c`。缓存清理原先只测源卷，账本把不同卷成功事务的净变化直接相加并在 C 盘仪表盘显示；D→C 备份甚至可能被误当 C 盘收益。现有缓存清理事务分别测源卷删除前后、备份卷复制前至最终日志写入前的可用空间；使用真实文件系统设备标识识别不同卷（Windows 协调器同步），同卷拒绝。源卷删除前测量失败仍阻断；删除后测量失败保留真实清理结果，空间值未知，不虚报中止或收益。
- 账本保留旧格式及原有去重键，新增已归属源卷/备份卷与有符号净变化；按卷累计成功事务的已归属测量（包括备份占用），不把未知卷或旧无卷标记录归入 C。主仪表盘及历史视图改为 C 盘已归属净变化/各卷明细，负值正常显示。累计不是当前空间或纯清理收益，恢复、失败事务及尚未接入卷归属的旧维护路径不等于已完整计量；历史记录不删除、不回填猜测。
- 新增 7 项定向测试，最初 4 项中 3 failed / 1 passed；修复后 68 passed（另 6 subtests passed），另有旧版 GUI 集成 3 passed，后者不计入 68。实际 Linux 两个文件系统 /tmp 与 /dev/shm 中，仅使用隔离测试文件，2 MiB 随机文件跨卷备份、清理、恢复 SHA-256 一致；一次实测源卷 +2,097,152 bytes、备份卷 -2,101,248 bytes（含备份目录/初始日志，受同期活动影响）。Windows 执行门仅在测试中模拟，未验证真实 Windows 盘符归属、Restart Manager、NTFS 或真实用户数据。核心源码和测试远端 blob 与本地版本一致；GUI/cleaner_center 按远端最新文本定点修改，旧工作区只验证同一逻辑及语法，未完成远端整仓 GUI 实测。
- 开发者 ChatGPT。后续优先将剩余独立清理/恢复/系统维护路径接入按卷计量、修复批量缓存执行实际成功状态与总容量预检，再推进系统级瘦身和可用安装包。G9 未放行，最新 Windows 构建/全量回归仍待验。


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


更新时间：2026-12-29
仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster
默认分支：main
当前版本：0.10.5
当前阶段：G8.0.7（完整源码远端备份）已完成并关闭；G8.1（Windows 实机验收）进行中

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
- 完整源码树：src/（83 项）、tests/（105 项）、packaging/（4 项）、docs/（15 项）、根目录配置与启动脚本（20 项）、G7/G8 历史 SHA-256 清单、G8.0.6-SHA256-MANIFEST.json、.gitattributes

## 3. 0.10.5 完整源码导入与核验结果（PASS）
### 3.1 来源与校验
- 原始 ZIP `CDriveMaster-G8.0.6-packaging-hardening.zip`（历史记录 SHA-256 `86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24`）在本轮执行环境中未找到，因此无法对本轮 ZIP 文件本身重新计算 SHA-256。
- 本轮使用工作区中完整的 0.10.5 源码工作树 `CDriveMaster-G8.0.6-packaging-hardening/CDriveMaster`，与 `G8.0.6-SHA256-MANIFEST.json`（version=0.10.5，227 项）逐文件大小与 SHA-256 核验：**227/227 通过，0 缺失、0 不匹配**。
- 敏感信息扫描：227 项内未发现 API 密钥、密码、Token 或个人扫描数据；仅包含应用内硬编码的安全确认口令常量（CONFIRM_TOKEN 等业务常量），属源码正常组成部分。未提交缓存、临时文件、构建产物或无关个人数据。

### 3.2 导入 commit
- 源码导入 commit：`4fabc816a914e41f36c2e93d895cef601f6b930b`
- 提交信息：`chore: import complete C Drive Master 0.10.5 source tree`
- 推送至 `origin/main`，未强制覆盖、未删除任何既有治理文档。
- 本轮导入文件总数：**229 项**（227 项 manifest 文件 + `G8.0.6-SHA256-MANIFEST.json` + `.gitattributes`），其中新增 222 项、修改 7 项；导入后 main 分支共 237 个文件。
- `.gitattributes` 设置 `* -text` 且仓库 `core.autocrlf=false`，确保跨平台检出保持原字节与哈希一致。

### 3.3 远端 227 项哈希核验
从 GitHub main 干净 clone 后逐文件重新计算大小与 SHA-256（针对 commit `4fabc816a914e41f36c2e93d895cef601f6b930b`）：
- manifest 条目：227
- 缺失：0
- 大小/SHA-256 不匹配：0
- 结果：**227/227 通过**

### 3.4 干净 clone 测试
从 `https://github.com/ecopoxileher62-ctrl/CDriveMaster.git` 重新干净 clone（Python 3.12.10 x64，pytest 9.2.0，tkinter 可用，隔离临时 HOME/LOCALAPPDATA）：
- Python 源码编译 `python -m compileall -q src tests`：**通过**
- GUI 模块导入 `cdrivemaster.gui` / `cleaner_center` / `gui_entry` / `cleaner_entry`：**通过**
- 全量自动化测试（pytest -q）：收集 524 项，**501 通过、4 跳过、19 失败**（耗时 72.53s）。
- 19 项失败集中在该 Windows 环境与原 Linux 开发环境的平台分支差异（`os.name`、Windows 命令调用、NTFS 硬链接/重解析点、管理员权限分支；其中 `test_windows_system.py` 触发的 `sc.exe` 被本机安全策略拦截）。这 19 项需作为 G8.1/G8.4 的平台兼容整改项复核，**不得将此前 Linux 环境的 524 项通过直接沿用为本轮结果**。

### 3.5 治理文档覆盖说明
导入 commit `4fabc816a914e41f36c2e93d895cef601f6b930b` 为使 227 项逐字节对齐 manifest，曾将 7 个与远端同名的治理/文档文件替换为 0.10.5 原始版本。随后的交接文档更新 commit 已恢复远端较新的治理版本（CHANGELOG.md、README.md、STATUS.md、docs/G8.0.5_RELEASE_NOTES.md、docs/G8.0.5_WINDOWS_ACCEPTANCE.md、docs/G8.0.6_RELEASE_NOTES.md、docs/ROADMAP.md），并补充本轮结果。因此最终 main 上：
- 220/227 项与原始 manifest 完全一致；
- 7 项治理/文档为有意保留的远端较新版本（均可从 commit `4fabc816a914e41f36c2e93d895cef601f6b930b` 回溯原始 manifest 版本）；
- 全部源码、测试、打包配置、启动脚本与 12 份历史 manifest 与原始 manifest 100% 一致。

## 4. P0 备份完成条件（全部达成）
1. 已核验 0.10.5 完整源码工作树 227 项 manifest。✅
2. 已按原始相对路径导入 src、tests、packaging、项目配置、启动脚本、历史 manifest 与相关文档。✅
3. 已从 GitHub 回读目录与关键路径。✅
4. 已对导入 commit 的远端干净 clone 完整核验 227 项大小与 SHA-256：227/227 通过。✅
5. 已在干净 clone 运行编译、GUI 导入和全量自动化测试，并真实记录 501 通过 / 4 跳过 / 19 失败。✅
6. 已更新本文件、START-HERE、STATUS、SYNC-REPORT、HANDOFF、docs/ROADMAP 与 Issue #1。✅

**结论：G8.0.7 完整源码远端备份 PASS（远端可恢复、其他开发端可独立接续；Issue #1 已关闭）。**

### 3.6 G8.0.7 收尾：19 项失败闭环与回归
- 逐项缺陷清单：`docs/G8.0.7_DEFECT_LIST.md`（9 项真实业务缺陷 + 10 项测试环境假设，含修复与回归结果）。
- 测试报告：`docs/G8.0.7_TEST_REPORT.md`。
- 修复后回归：524 收集，**520 passed, 4 skipped, 0 failed**（4 项跳过均为 POSIX 分支在 Windows 上的设计内跳过）。
- 额外修复：Windows 构建脚本 4 项缺陷、两份 PyInstaller spec 路径、Windows Update 只读诊断查询、验收清单契约措辞。
- Windows 11 x64 便携版重建成功（ZIP SHA-256 `218e21f67d22bc6e33bdc3fe7f3558f3f1d6c01e675057aa1f3a687cd70873ac`）；修复两个 EXE 缺失 DPI 感知声明的真实打包缺陷，新增 `packaging/windows/cdm_windows.manifest` 与回归测试；pytest 521 passed / 4 skipped。
- 隔离可恢复环境端到端验收 4/4 PASS（跨卷缓存清理、逻辑删除量与卷级净变化分开测量、删除失败回滚、中断恢复冲突阻断、同卷隔离与不覆盖恢复、中文/空格/深层路径启动），ZIP 解压与两个 EXE 启动 PASS；详见 `docs/G8.1_ISOLATED_ACCEPTANCE_REPORT.md`。
- Inno Setup 编译器门禁已解除，Windows 11 x64 完整构建与安装/升级/卸载链路 17/17 PASS（见 `docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.md`）。
- **发布包已纳入远端备份**：`release/0.10.5/` 内含安装包、便携包与完整 SHA-256 清单，干净 clone 后 `sha256sum -c SHA256SUMS.txt` 两项 OK（见 `docs/G8.3_STAGE_REPORT.md`）；自动化核验 `tools/acceptance/delivery_package_verification.py` 15/15 PASS。
- Windows 10、真实 DPI/分辨率矩阵与高影响系统治理真实变更仍需独立环境完成。
- G8.2 / G8.3 隔离环境验收：`tools/acceptance/g82_g83_isolated_acceptance.py` 13/13 PASS；修复 5 项高影响系统变更审计日志与风险披露缺陷；pytest 527 passed / 4 skipped / 0 failed。报告与缺陷清单见 `docs/G8.2_G8.3_ISOLATED_ACCEPTANCE_REPORT.md`、`docs/G8.2_G8.3_DEFECT_LIST.md`。真实高影响系统操作 L4 仍未执行。

## 5. 远端接手入口
新开发端按顺序读取：START-HERE.md → PROJECT_CHARTER.md → DEVELOPMENT_RULES.md → STATUS.md → 本文件 → HANDOFF.md / HANDOFF-PROMPT-0.10.5.md → docs/ROADMAP.md → docs/G8.0.6_RELEASE_NOTES.md → docs/G8.0.5_WINDOWS_ACCEPTANCE.md → GitHub Issue #1。

## 6. 后续开发计划与负责人
- G8.1（P1）：Windows 10/11 x64 实机安装、运行、升级、卸载、DPI/路径兼容验收；负责人：Windows 实机验收开发端（用户负责最终使用体验验收）。
- G8.2（P1）：真实清理效果、空间释放及失败恢复验收；负责人：Windows 实机验收开发端。
- G8.3（P1）：休眠、虚拟内存、系统还原/卷影副本专项安全测试；负责人：Windows 实机验收开发端。
- G8.4（P2）：修复实机缺陷，含本轮 19 项 Windows 平台测试差异复核；负责人：应用开发端。
- G9（P2）：正式发布候选、安装包签名/哈希、发布说明和交付验收；负责人：发布负责端。

## 7. 项目隔离与安全
C Drive Master 与 Natural-Stone-Studio 完全独立。禁止交叉提交任何代码、文档、Issue、版本或发布包。不得提交密钥、个人数据、真实用户扫描记录。高风险系统操作只在可恢复测试环境进行，并逐项确认。

## 8. 当前明确结论
**完整 0.10.5 源码树已在 GitHub main，导入 commit `4fabc816a914e41f36c2e93d895cef601f6b930b`，227/227 远端哈希核验通过，干净 clone 可编译、可导入 GUI、可运行全部测试；G8.1 已完成 Windows 11 便携构建、DPI manifest 修复与隔离可恢复环境端到端验收，但安装包链路受阻、Windows 10 与真实显示/高影响实机验收尚未完成。**
