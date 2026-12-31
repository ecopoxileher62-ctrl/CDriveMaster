# C Drive Master — 当前开发状态

## 2027-01-01 — ChatGPT：Temp Cleaner / WER / 隔离全链路双平台回归通过

- GitHub Actions `53031835632`：Windows **138 passed / 12 subtests passed**；Ubuntu **135 passed / 3 skipped / 12 subtests passed**。编译步骤通过。覆盖分页文件迁移、休眠事务、还原点/VSS/WinRE 保护、恢复面板文案、系统变更日志、空间测量、Temp 清理发现与执行、临时文件隔离/恢复/到期门、WER 报告隔离/恢复。
- Temp Cleaner 返回路径改为保留用户可读的长路径形式，同时内部依然使用规范化真实路径验证与去重；本次 Windows 与 Ubuntu 测试均通过。
- 这仍是定向系统治理回归，不是整仓全量回归、真实 Windows 10/11 客户端验收或实际生产清理。全量 GUI/Tk 相关 runner 环境失败仍有记录，后续需在合适的桌面环境完成视觉/交互测试。
- 未运行真实分页文件 WMI 变更、系统还原点删除、VSS 配额调整、Temp/WER 真实目录清理；没有对生产机做系统修改。G9 未放行。


## 2027-01-01 — ChatGPT：WER 恢复修复双平台通过；Temp 根路径显示规范化

- GitHub Actions `53031617245`：Windows **125 passed / 12 subtests passed**；Ubuntu **122 passed / 3 skipped / 12 subtests passed**。新增 WER 报告隔离/恢复回归通过，确认 Windows 长短路径别名问题已修复；Temp 隔离、到期删除、哈希校验、恢复冲突门均通过。
- 进一步修复 Temp 根目录发现结果：扫描时使用 resolve 后的短路径作为返回值，会把 Windows 8.3 用户目录展示给用户，且与用户传入路径字符串不一致。现在内部仍按规范化真实路径做验证/去重，返回用户提供的可读路径拼写；后续预览和执行会再次解析校验。长路径测试改为适应系统 LongPathsEnabled 策略：系统本身允许无前缀长路径时跳过“普通 stat 必须失败”的环境假设，但仍验证扩展路径读写。
- 新增 temp_cleaner 定向测试到双平台 CI；本次路径显示修复尚未进入 Actions，等待下一次验证。
- 全量 UI/Tk、隔离目录之外其他模块的历史失败仍未全部清零；G9 未放行，未对生产文件执行清理。


## 2027-01-01 — ChatGPT：WER 隔离恢复路径别名缺陷修复（待回归）

- WER 定向测试首次纳入 CI 后，Ubuntu 通过；Windows 2 项恢复测试失败：文件成功隔离，但恢复阶段用词法 is_relative_to 比较清单中的长路径与批次目录 resolve 后的 8.3 短路径，导致合法隔离文件被误判越界，既未恢复也未记录冲突。
- 已统一复用临时文件隔离的规范路径包含判断，WER 移动/恢复阶段校验源路径在批次内、目标路径在 Windows 根目录内，并检查重解析点；目标冲突使用 lexists 判断，避免覆盖后来创建的文件。
- 尚未通过新一轮 Windows/Ubuntu Actions；没有对真实 WER 报告执行移动或恢复。


## 2027-01-01 — ChatGPT：Windows 隔离路径规范化双平台回归通过

- GitHub Actions `53031190350`：Windows **119 passed / 12 subtests passed**；Ubuntu **116 passed / 3 skipped / 12 subtests passed**。覆盖系统治理与新增临时文件隔离/到期清理回归。Windows 短路径/长路径别名修复通过对应隔离和到期测试，包含隔离目录不能放入 Temp 根目录的拒绝门。
- 在同一 CI 中追加 WER 报告隔离测试，检查既有 Windows runner 的 WER 归档隔离失败是否可复现；尚待新运行结果。
- 当前仍未对真实用户 Temp/WER 文件执行移动或删除；测试仅在临时目录中运行。


## 2027-01-01 — ChatGPT：Windows 临时文件隔离路径别名缺陷修复（待回归）

- 最新恢复能力/WinRE/OEM 定向 CI 53030764878：Windows **97 passed / 12 subtests passed**；Ubuntu **94 passed / 3 skipped / 12 subtests passed**。GPT Recovery GUID、隐藏/无默认盘符保护识别和 GUI UNKNOWN 文案测试均通过。
- 复核此前 Windows 全量测试失败发现真实路径安全/兼容缺陷：隔离根使用 Path.resolve() 返回 Windows 短路径（8.3），预览候选或用户选择的隔离目标仍为长路径；原 _is_within 仅作词法父子比较，导致合法候选被误判越界，也可能漏掉“隔离目录位于 Temp 内部”的拒绝条件。现改为对路径做真实路径规范化、大小写规范化及 commonpath 比较；移动前对候选做严格解析后再计算相对路径；隔离目标内部检查也使用规范化路径。
- 将临时文件隔离、隔离到期检查及其回归测试加入系统治理 CI，准备验证 Windows 短/长路径别名差异。该修复尚未运行新 CI；不能算已通过。
- 全量 Windows 测试此前还存在 GUI runner Tcl/Tk 缺失、屏幕尺寸差异、临时路径别名、MAX_PATH 默认策略等失败；逐项区分中。没有真实用户文件被移动或删除。


## 2027-01-01 — ChatGPT：WinRE/OEM 回归测试数据修正

- 本次 Actions `53030625710`：Ubuntu 系统治理回归为 `93 passed / 3 skipped / 12 subtests passed`，仅 1 项新 VSS 测试失败；Windows job 仍在执行时发现同一测试数据问题。失败是 Python 测试夹具将 JSON 布尔值写成小写裸标识符 `true`，导致 NameError，不是产品代码失败。
- 已将夹具改为 Python 布尔值 `True`，等待下一次双平台运行确认。当前不计为通过。


## 2027-01-01 — ChatGPT：WinRE/OEM 分区识别加固与恢复面板透明化

- VSS/恢复分区审查继续深入：原分区盘点只取 `Type`，对 OEM 使用 GPT recovery GUID、MBR 0x27、隐藏/系统/启动/无默认盘符的分区识别证据不足。现在只读采集 `GptType`、`MbrType`、`IsHidden`、`IsSystem`、`IsBoot`、`NoDefaultDriveLetter` 等元数据；Windows Recovery GPT GUID、MBR 0x27、Recovery/Reserved 类型以及隐藏/系统/启动/无盘符分区进入保护清单并记录保护原因。此分类是保守保护，不会改动分区。
- GUI 进一步明确显示分区表是否已核验；UNKNOWN 时明确提示暂不列为可回收，即使当前没有 VSS 关联卷也显示核验状态；VERIFIED 时显示受保护分区数量。新增纯格式化回归覆盖未知盘点与无 VSS 卷情形。
- 上一版恢复面板与卷序列号代码的定向 CI：Windows 92 passed / 12 subtests passed；Ubuntu 89 passed / 3 skipped / 12 subtests passed。当前新增 GPT/MBR/隐藏分区识别与最新 GUI 文案尚未进入该次 CI，等待本次提交后重跑。
- 本轮仍未在真实 Windows 客户端读取 WinRE/OEM 分区、未执行分页文件修改/重启、未调整 VSS 配额或清理还原点。托管 runner 测试不替代真实 Win10/11 实机。G9 未放行。


## 2027-01-01 — ChatGPT：恢复能力面板状态文案修正

- GUI 复核发现，新增的系统保护状态虽然已由只读模块独立返回，但面板仍主要根据“还原点数量”判断，可能把“保护关闭/状态未知”显示成“未读取到还原点”；VSS 分区盘点 UNKNOWN 也可能因 `protected=True` 的 fail-closed 标记而被文案误称为“已保护恢复分区”。
- 已调整恢复能力面板：系统保护明确显示“未启用 / 状态无法确认 / 已启用但没有还原点 / 有还原点”；VSS 分区元数据未知时显示“保护状态未知，暂不列为可回收”，只有识别到 Recovery 分区才显示“已识别并保护”。
- 新增无 Tk 窗口创建的纯格式化测试 4 项，并纳入双平台系统治理 CI。此 GUI 文案改动与测试尚未经过新一轮 Actions；不代表 GUI 实机视觉验收。


## 2027-01-01 — ChatGPT：G9 候选 / 双平台系统治理回归通过与目标卷身份绑定

- 定向 GitHub Actions `53029759223` 已完成：Windows runner **91 passed / 12 subtests passed**；Ubuntu runner **88 passed / 3 skipped / 12 subtests passed**。两个 job 均成功，覆盖分页文件迁移/快照/重启验证、休眠事务、还原点、VSS、恢复中心、系统变更日志、空间测量及组件清理。它是定向系统治理回归，不是整仓全量测试或 Win10/11 实机验收。
- 分页文件迁移进一步收紧：执行前不只检查目标盘符、固定磁盘类型、NTFS 和实时容量，还读取并绑定目标卷序列号；若同一盘符在计划后被另一块磁盘替换、卷序列号变化或缺失，执行前阻断。计划旧格式缺少卷序列号时需重新扫描生成，不能直接沿用。
- 新增“相同盘符但卷序列号不同”拒绝测试。该最新改动尚未进入刚完成的 Actions 运行，需随下一次提交重新跑定向回归。
- 全量套件此前仍有已记录的 runner 环境失败：Ubuntu 643 passed / 14 failed / 3 skipped；Windows 630 passed / 22 failed / 8 skipped。主要包括 GUI/Tk 运行环境、Windows 路径模拟、临时目录/隔离事务及 MAX_PATH 默认策略差异；没有将这些结果计为通过，后续需逐项区分真实产品缺陷与测试假设。
- 没有执行真实 WMI 分页文件修改、重启、VSS 配额调整或还原点清理。Win10/11 客户端、真实 WinRE/OEM 机器差异、GUI 视觉、安装包仍待验收，G9 未放行。


## 2027-01-01 — ChatGPT：CI 首轮全量回归审计与系统治理测试范围调整

- 首次全量 GitHub Actions 运行 `53029350728`：Ubuntu `643 passed / 14 failed / 3 skipped`；Windows `630 passed / 22 failed / 8 skipped`。编译步骤均通过。失败集中在：无显示/Windows runner Tcl/Tk 资源不完整的 GUI 测试；测试通过 monkeypatch 全局 `os.name` 改变 pathlib 路径语义；Windows runner 的 MAX_PATH 默认策略与测试假设不同；隔离/临时目录测试在 Windows runner 的路径别名与临时路径环境差异；以及旧 VSS 测试桩要求命令名以 `vssadmin.exe` 结尾。
- 已修正 VSS 默认命令名为 `vssadmin.exe`（不依赖 PATH 命中，Windows 仍按系统命令解析），组件存储计划用字符串保留展示路径，Windows-only 路径前缀测试明确平台限制，WinSxS 的模拟非 Windows执行测试避免在非目标平台误构造另一平台 pathlib 路径。
- CI 工作流现调整为明确命名的“System governance tests”，只运行分页文件、休眠、还原点、VSS、恢复中心、变更日志、空间测量和组件清理的定向回归模块；不将 GUI/Tk、Windows 长路径环境假设及其他独立临时文件治理集成测试混入该门禁。全量测试结果与未解决失败已保留记录，不隐藏、不声称全量通过。
- 下一次推送将触发定向双平台回归；仍待实际 job 结果。托管 Windows runner 不代表 Win10/11 客户端实机验收；本轮未运行真实系统变更。


## 2027-01-01 — ChatGPT：首次 CI 失败修复（分页文件测试结构）

- GitHub Actions 首次运行 `53029074640`：Windows 与 Ubuntu 两个 job 均失败。Windows 日志明确显示 `tests/test_pagefile_migration.py:61 IndentationError`，原因是前轮通过文本追加测试时，部分方法落在 `unittest.main()` 之后，且有一个测试引用未定义的临时目录变量；这是测试文件组织缺陷，不是产品运行时测试失败。
- 已完整重建 `tests/test_pagefile_migration.py` 与 `tests/test_pagefile_snapshot_persistence.py`，将全部测试方法放回测试类和 main 入口之前，所有执行测试都使用隔离临时目录、注入目标盘只读检查器，并明确当前系统卷。未改变产品功能代码。
- 修复后等待下一次 Actions 运行。尚不能报告通过；需查看 Windows/Ubuntu job 的实际 pytest 结果并继续修复。


## 2027-01-01 — ChatGPT：G9 候选 / 恢复能力只读核验加固与 CI 首次接入

- 基线 `150c57cd47b6e7ea68bc5ad081d7d45db2f4b20f`。审查还原点模块发现此前用“是否有还原点”推断“系统保护是否开启”，会把“保护已开启但尚无还原点”误报为未知，也无法识别“保护关闭但仍存在旧还原点”。现在独立读取 `root/default:SystemRestoreConfig.RPStatus`，并单独枚举还原点；查询失败时保护状态保持 UNKNOWN，不从数量推断。系统保护关闭或状态未知时，保留策略不再建议清理还原点。仍只读，不创建/删除还原点。
- 审查 VSS 模块发现分区表查询失败、超时或 JSON 异常会被降级为空列表，随后把 VSS 已用空间标为可回收。现在分区元数据读取失败时标记 inventory UNKNOWN，所有相关卷 reclaimable=false（fail closed）；成功读取后才分类，Recovery/Reserved 类型分区继续保护。未调整配额、未删除卷影副本、未修改分区。
- 新增还原点状态测试与 VSS 分区查询失败/正常/Recovery 分区测试。注意：本轮测试代码已入库，**尚未执行测试**；需要 GitHub Actions 首次运行确认结果。
- 新增 `.github/workflows/unit-tests.yml`，推送/PR 后在 Ubuntu 与 Windows 托管 runner 上运行 Python 3.11 compileall + pytest。Windows runner 是托管 Windows Server 环境，仅用于自动化单元测试，不作为 Windows 10/11 客户端实机验收，也不运行真实系统治理变更或构建正式客户端安装包。
- 当前仍无真实 Win10/Win11 可回滚测试机，分页文件 WMI 变更/重启验证未执行；系统保护/VSS 的真实 Windows 查询、GUI 展示与 OEM/WinRE 机器差异仍待实机核验。G9 未放行。
- 开发者 ChatGPT。下一步先读取本次 push 触发的 GitHub Actions 结果，修复 CI 失败；再扩展 WinRE/OEM 只读探测证据并核对 GUI 对 UNKNOWN 状态的展示。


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

## G8.4 L4 实机验收与真实缺陷修复（2026-12-30）
- 新增 L4 实机验收套件 `tools/acceptance/l4_live_acceptance.py`：**6/6 PASS**（真实只读治理诊断、真实跨卷清理+卷级净变化实测+真实恢复、真实 >260 字符长路径、真实 EXE 窗口枚举/截图/关闭、真实缩放几何可达性、高影响治理只读就绪度）。证据：`docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.md` / `.json`。
- **修复 3 项真实缺陷**：①主窗口固定 1120×760 在 100% 缩放下即裁切内容（实测内容需 1407×1325）→ 改为滚动容器 + 自适应几何；②`LongPathsEnabled=0` 时 >260 字符路径的 mkdir/stat/scandir 全部失败 → 新增 `windows_paths.py` 扩展路径支持并接入 6 个扫描模块；③关闭窗口后残留 after 回调产生 Tcl 报错 → 增加 WM_DELETE_WINDOW 定时器清理。
- 重建产物：便携 ZIP SHA-256 `401e4882f4ce48b9ee064c22132fd2e58cb6c3d75037dfaf3f3ecdc26bf1d101`；安装包 SHA-256 `1ba30dc6e7e80b20736cd9824747bbb099121b2de1bbd04838f09721ad6c7452`。
- 新增 14 项回归测试；全量回归 **541 passed / 4 skipped / 0 failed**；隔离套件 `g82_g83_isolated_acceptance.py` 13/13 PASS。

## G8.2 系统级核心功能与产品完善（2026-12-30）
- **补齐系统级只读能力**：新增 `analysis/restore_points.py`（还原点识别与保留建议，工具不删除还原点）与 `analysis/vss_storage.py`（`vssadmin` 卷影存储占用/上限解析，中英文输出，识别 WinRE/OEM 恢复分区并标记 `protected`、不列为可回收）。
- **界面新增**「系统治理 → 恢复能力现状（只读，不会改动系统）」面板，用日常语言说明还原点数量、卷影占用与保留策略。
- **普通用户 + 中文用户名全链路实测通过**：新建本地标准用户 `CDM测试用户` → 静默安装 0.10.5（中文+空格路径）→ GUI 启动 → 覆盖升级 0.10.6 → 卸载；程序文件/快捷方式/注册表按预期清理，用户数据 SHA-256 全程不变；验收后账户与 profile 已删除。证据 `docs/evidence/standard-user-acceptance-2026-12-30.json`。
- 重建产物：便携 ZIP SHA-256 `a337db21df451814dcc4160a9219aa82892054f6f5b5b6a0a50830246792d01c`；安装包 SHA-256 `e6c468e899c5ec8532583b0156af313f23cdba7ce8bb267e1f1e5169060b9ebd`。
- 验证：L4 实机 6/6 PASS、安装链路 17/17 PASS、G8.2/G8.3 隔离 13/13 PASS（无沙箱）、自动化 **554 passed / 4 skipped / 0 failed**。
- 交付物索引：`docs/G8.2_DELIVERY_INDEX.md`；报告：`docs/G8.2_WINDOWS_ACCEPTANCE_REPORT.md`、`docs/G8.2_SYSTEM_CORE_FUNCTION_REPORT.md`、`docs/G8.2_CLEANUP_SAFETY_LOOP_REPORT.md`。

## G8.3 交付包与兼容准备（2026-12-30）
- **安装包已纳入远端可恢复位置**：`release/0.10.5/` 内含安装包、便携包与完整 64 位 SHA-256 清单（此前 `dist/` 被忽略，远端无可恢复副本）。
- 新增 `tools/acceptance/delivery_package_verification.py`：**15/15 PASS**（发布包完整性、清单一致、版本号一致、ZIP 内容、源码可导入）；干净 clone 后 `sha256sum -c SHA256SUMS.txt` 两项 OK。
- **修复真实缺陷**：两个 EXE 原无任何版本资源 → 新增 `packaging/windows/version_info.txt` 与 `version_info_cleanupcenter.txt`，重建后 FileVersion/ProductVersion = 0.10.5；构建脚本在版本资源与 `pyproject.toml` 不一致时拒绝打包。
- 产物：安装包 SHA-256 `0d6ed1a40016d1ce23dc78b245899fabf14ee56a7058d8188d761ad40bbd9246`；便携包 `100bb86e28a9622342a91babe6bb4aee981bc3f7338b630a5a520d61d4d78816`。
- 新增 `tools/acceptance/g83_high_impact_live_verification.ps1`（带快照测试机中执行休眠/分页文件/还原点/卷影配额的前后对照与回退验证）；新增 `tools/acceptance/capture_governance_panel.py` 与真实截图 `docs/l4-evidence/system-governance.png`。
- 回归 **556 passed / 4 skipped / 0 failed**；安装链路 17/17 PASS。阶段报告 `docs/G8.3_STAGE_REPORT.md`。

## G8.3 最终实机验收（2026-12-30 晚）
- **远端备份完整性**：本地与 `origin/main` 文件树逐项一致；统计口径统一为 源码 87 / 测试 111 / 验收工具 8 / 打包 7 / 发布包 3 / 文档与证据 40 / 根目录 31，合计 **287**（此前 276 为提交前工作树计数）。
- **其他开发端仅凭 GitHub 恢复全部成果（干净 clone 实测）**：`sha256sum -c SHA256SUMS.txt` 两项 OK；新增 `release_package_smoke.py`（解压并真实启动两个 EXE）**13/13 PASS**、新增 `bootstrap_check.py`（接续自检）**7/7 PASS**。
- **真实窗口尺寸矩阵（新）**：`gui_interaction_matrix.py` **9/9 PASS**（1366×768 / 1920×1080 / 2560×1440，内容可达、按钮在窗口内、命令链路可触发）；证据类型已区分：窗口尺寸与系统 DPI 真实，按钮为程序内事件派发（本会话无交互输入队列）。
- **代码签名自动化准备**：`build_windows.ps1 -SignPfx/-SignPassword/-TimestampUrl` 签名并要求 `Valid` + 时间戳证书；`code_signing_status.py` 真实报告 3 个产物均 `NotSigned`、`signtool NOT_FOUND`（未伪造签名状态）。
- **环境阻断实测证据**：Hyper-V 功能 `Disabled`（启用需重启）、`HypervisorPresent=False`、VMware/VirtualBox/QEMU 未安装、`VirtualizationFirmwareEnabled=True`；单显示器 1920×1080 @100%。
- 最终报告 `docs/G8.3_ACCEPTANCE_REPORT.md`；环境需求与一键命令 `docs/G8.3_TEST_ENVIRONMENT_REQUIREMENTS.md`。

## G8.3.4 长路径内容闭环与虚拟化验收准备（2026-12-30 晚）
- **修复真实缺陷**：重复文件检测在 >260 字符路径下抛 `FileNotFoundError`（`Path.resolve(strict=True)`、`Path.is_dir()`、`Path.stat()` 三处对长路径均失败）→ 改用长路径安全实现，重复检测在 714 字符路径下正常检出 1 组重复（`hash_errors` 为空）。
- 新增 `tools/acceptance/long_path_content_verification.py`：**7/7 PASS**（`LongPathsEnabled=0` 下 stat、内容读取、SHA-256 校验、复制、目录遍历、重复检测全部通过，普通 Win32 路径按预期失败）。
- 新增 `tools/acceptance/windows10_vm_harness.ps1`：Hyper-V 全自动 Windows 10 x64 验收 harness（无人值守应答文件 → 创建 Gen2 VM → 安装 Python → 复制源码 → 跑三套验收 → 检查点 → 高影响变更与回退 → 证据回传宿主），脚本语法与应答文件 XML 均已自动校验。
- 新增 `tools/acceptance/dpi_user_assisted_evidence.ps1`：用户在系统设置改真实缩放并重新登录后运行一次即产出真实 DPI 证据。
- 新增 6 项回归测试；全量回归 **563 passed / 4 skipped / 0 failed**。
- 新增阻断证据：Windows 10 ISO 无法自动获取（微软下载页为 JS 动态渲染，`fwlink` 在本网络被 bing 重定向，直链模式 404）；`Get-WindowsOptionalFeature` 仍为 `Disabled`、`HypervisorPresent=False`。

## G8.3.5 隔离验收环境落地（2026-12-30 晚）
- **Hyper-V 与 Windows Sandbox 已在宿主启用**（`Get-WindowsOptionalFeature` = Enabled，`RestartNeeded=True`，需重启一次生效）。Sandbox 提供可丢弃的隔离会话：沙箱内的高影响变更随沙箱销毁而回滚，等价于快照恢复。
- 新增沙箱验收链路：`tools/acceptance/cdm-acceptance.wsb`（映射仓库 + 登录即执行）、`sandbox_runner.ps1`（沙箱内自动装 Python、跑四套验收、执行高影响验证并回写证据）、`run_sandbox_acceptance.ps1`（宿主启动沙箱并等待证据、自动关闭沙箱）。
- 新增 `tools/acceptance/windows10_vm_harness.ps1`：Hyper-V Gen2 客户机无人值守安装 + 三套验收 + 检查点 + 高影响变更与回滚 + 证据回传（应答文件 XML 与脚本语法纳入回归）。
- **修复真实缺陷**：`tools/acceptance/*.ps1` 全部改为 UTF-8 with BOM —— Windows PowerShell 5.1 会把无 BOM 文件按 ANSI 读取，含中文正则的脚本因此语法损坏（实测 `g83_high_impact_live_verification.ps1` 无法解析）；已加回归守卫禁止再犯。
- **修复真实缺陷**：DISM 组件存储只读分析超时上限 1800 秒 → 120 秒，超时返回明确提示；此前在系统待重启状态下会把界面与测试挂住十余分钟。
- 0.10.6 升级测试包入库 `release/0.10.5/upgrade/`（SHA-256 `09f6907b6b170aee0b9ba3adfa0f38f5d707ab48e5519fac822610a1d9f37ac28`）；安装链路套件在无 Inno Setup 编译器时自动复用该包（实测 17/17 PASS）。
- 回归 **567 passed / 4 skipped / 0 failed**。

## G8.3.6 沙箱容器链路的真实阻断与加固（2026-12-30 晚）
- **诊断沙箱启动失败（真实错误码）**：Windows Sandbox 报 `0x80700003 系统找不到可启动的容器`；宿主 `Get-WindowsOptionalFeature` 显示 `Containers` 为 `Disabled` → 已启用（`RestartNeeded=False`），但 `cexecsvc`（容器执行服务）尚未注册、`hns`/`vmcompute` 之外缺少容器执行组件 → 需要一次重启让 Windows 正确注册并启动容器服务。
- **加固沙箱脚本**：`sandbox_runner.ps1` 改为优先用 `curl.exe` 下载 Python（沙箱内 `Invoke-WebRequest` 曾静默失败），失败时回退 `Invoke-WebRequest` → `winget`；每次失败都写入 `sandbox.log` 并探测网络可达性；修复 PowerShell 5.1 下数组尾随逗号导致的语法错误（该文件已统一 UTF-8 BOM）。
- 宿主重启后复验：回归 **567 passed / 4 skipped / 0 failed**；L4 实机 6/6 PASS（重启后无回归）。

## G8.3.7 高影响系统治理沙箱实机验收（2026-12-31）
- **Windows Sandbox 已在宿主启用并成功完成一次完整隔离验收**：沙箱内真实执行休眠/分页文件/还原点/卷影配额的前后对照与回退，销毁沙箱即回滚，生产机未受影响。报告 `docs/G8.3.3_SANDBOX_HIGH_IMPACT_REPORT.md`，原始证据 `docs/sandbox/`。
- **分页文件**：系统托管 → 显式配置（`InitialSize=2048/MaximumSize=4096`）→ 回退系统托管，三项校验全部通过。
- **系统还原点**：`Checkpoint-Computer` 真实创建 1 个，还原点数量 0 → 1（产品不提供删除接口）。
- **卷影副本配额**：C: 最大配额 4,284,229,878 → 8,568,459,756 字节 → 回退 4,284,229,878 字节，两条 `vssadmin resize` 均返回 `Successfully resized`。
- **休眠**：沙箱固件不支持休眠（`powercfg /a` 明确输出「系统固件不支持休眠」），如实标记为不适用，未当作通过。
- **沙箱内同时通过**：安装链路 17/17、GUI 尺寸矩阵 9/9、长路径内容 7/7、L4 实机 5 PASS / 1 SKIPPED（跨卷清理因沙箱只有单卷）。
- **修复 10 项真实缺陷**，其中影响产品的一项：`analysis/vss_storage.py` 的卷头正则只识别 `Volume:`/`卷:`，而英文 Windows 实际输出为 `For volume: (C:)` —— 英文系统上卷影占用与配额完全读不出来。已修复并新增 3 项中英文回归测试。
- 回归 **570 passed / 4 skipped / 0 failed**。

## G8.4 签名链路、DPI 实测与 Windows 10 环境（2026-12-31）
- **代码签名链路完整跑通**：安装包与两个 EXE 已用代码签名证书签名并带 DigiCert 时间戳；把证书装入受信任根后三个产物状态均为 **Valid**（此前是 `UnknownError` 而非 `NotSigned`——签名已嵌入，只是自签名发行者不在受信任根）。缺的仅是受信任机构签发的证书本身，构建与签名代码无需改动。脚本 `tools/acceptance/selfsign_release.ps1` 与 `tools/acceptance/verify_signing_trust.ps1`，证据 `docs/evidence/signing/`。
- **DPI 真实机制已定位**：验收改为每个缩放级别启动独立进程并读取系统实际给出的 DPI。宿主与沙箱内实测均为 **96 DPI 不变**——Windows 11 忽略注册表缩放值，真正的缩放由显示驱动控制，而本机 NVIDIA 驱动的缩放不通过标准 Win32 显示接口暴露。`tools/acceptance/display_capability_probe.py` 可在任意机器上判定该机器是否具备真实缩放能力。
- **新增嵌套标签页裁切检查**：1920 / 1600 / 1366 / 1200 四种宽度下逐个切换内层标签页，**4/4 PASS 无裁切**。
- **Windows 10 镜像已获取并校验**（21H2 x64 企业评估版，5 344 178 176 字节，SHA-256 `69efac1df9ec8066341d8c9b62297ddece0e6b805533fdb6dd66bc8034fba27a`），下载与校验脚本入库 `release/0.10.5/windows10-media/`。该镜像**无 El Torito UEFI 引导记录**，Gen2 客户机报 "boot loader failed"；已定位并修正 harness 的 7 个真实缺陷（不存在的 DVD cmdlet、数据盘占用 DVD 槽位、不存在的固件参数、控制器 cmdlet 名、仓库路径层级、ISO 缺 Joliet 路径、引导顺序）。
- 沙箱内（Win11 企业版 26100）：安装链路 **17/17**、GUI 尺寸矩阵 **9/9**、长路径 **7/7**、DPI 布局 **8/8**、标签页裁切 **4/4**、L4 **5 PASS / 1 SKIPPED**；高影响治理的分页文件、还原点、卷影配额三项真实变更并回退通过；签名信任链三个产物全部 Valid。
- 回归 **570 passed / 4 skipped / 0 failed**。阶段报告 `docs/G8.4_STAGE_REPORT.md`。

## G8.5 Windows 10 介质引导诊断与 guest harness 修复（2026-12-31）
- **Win10 介质引导的根因已定位并逐层排除**：镜像带完整 EFI 程序，但**没有任何可供固件使用的引导记录**（ISO 9660 的 Boot Record 的 catalog 指针为 0，UDF 无 El Torito Boot Record，全盘无 `BOOT2` 标识）。Gen1 与 Gen2 实测均不引导，磁盘无写入、心跳不出现。
- **虚拟磁盘引导路线被证明原理上不成立**：微软的 `\EFI\BOOT\BOOTX64.EFI` 实为 `cdboot.efi`（"cd boot"）的封装，只把介质当作光盘处理。相关脚本已删除，不留误导。
- **自建 UEFI 引导介质**：`tools/acceptance/build_uefi_media.py` 用微软自己的 `efisys.bin` 引导镜像，配合 ISO 9660 + Joliet + UDF 三棵树，并按 ISO 9660 / El Torito / UEFI 三份规范补齐两处库不写的内容（boot catalog 指针与 `0x55AA` 签名；EFI 媒体类型 239 与平台 id 239）。检测器读出 `UEFI: media type 239, 2880 sectors, load rba 338`（2880 × 512 = 1.44 MB，正是 `efisys.bin` 大小）。
- **harness 的 8 处真实缺陷全部修复**：答案文件名为 `unattend.xml`（Setup 只认 `autounattend.xml`）、应答介质在启动之后才挂载、分区写成 64 MB（Size 单位是 MB）、编造的 ProductKey、依赖仓库中不存在的解释器导致六个套件静默跳过、并发运行互抢磁盘、用集成服务心跳判定"安装完成"、安装目标分区靠猜。新增 `package_guest_python.ps1`（含 tkinter）、`harness.lock` 互斥锁，并把安装目标改为独立单分区磁盘（`DiskID 0 / PartitionID 1`）。
- **新增引导盘构建与固件日志工具**：`build_boot_disk.ps1`（承载通用引导器 + 安装环境的 ESP 磁盘）、`capture_uefi_log.ps1`（把固件控制台接到串口）、`boot_probe.ps1` 支持从磁盘引导。
- **Win10 实机验收取得实质突破**：改用 **QEMU + EDK2 参考固件（OVMF）** 后，Hyper-V 固件与介质之间的纠缠被分开——OVMF 明确报告微软原介质 `Time out`（引导不了）、自建介质 `No bootable option`（UDF 树里没有引导记录），而**从引导磁盘 + 通用引导器启动成功，Windows Setup 真的跑了起来**（语言 → Install now → 许可条款 → 安装类型 → `1 Collecting information / 2 Installing Windows`）。修正的每处都是真实缺陷：OVMF 变量区被填成引导代码、引导器版本与被装版本不匹配（须取自 `install.wim`）、`<ProductKey>` 缺失（Setup 明确报错）、答案文件放在介质根目录不生效（须用 wimlib 注入 `boot.wim` 的 `Windows\Panther\`）、缺 `<InstallFrom>`/`<InstallTo>`。调试手段本身是突破：QEMU monitor 的 `screendump` 把纯黑屏变成可读错误信息。详见 `docs/G8.5_WIN10_MEDIA_AND_HARNESS_REPORT.md`。
- 回归 **593 passed / 4 skipped / 0 failed**（新增 23 项契约测试）。

## 尚未完成/未验证
- Windows 10 x64 实机运行：镜像无 UEFI 引导记录；已按 ISO 9660 / El Torito / UEFI 规范自建合规介质，Hyper-V UEFI 仍不引导，阻断点为 Hyper-V UEFI 与微软引导件的兼容性，需官方可引导介质或实体机。详见 `docs/G8.5_WIN10_MEDIA_AND_HARNESS_REPORT.md`。
- 真实 125/150/200% DPI：显示驱动不暴露缩放接口，注册表方案被 Windows 11 忽略，需显示缩放可编程的机器。
- 高影响治理中的**休眠关闭/释放**与**分页文件跨盘迁移**：沙箱固件不支持休眠且只有 C: 一个卷。
- 普通用户下的系统级写入功能（需管理员权限，属产品定位待定项）。
- 面向公众分发的正式签名：需受信任机构签发的 PFX 证书；自签名证书已证明链路正确。

## 下一步顺序
1. P1：在带快照的多卷 Hyper-V 客户机补做休眠关闭/释放与分页文件跨盘迁移的真实变更与回退。
2. P1：在独立 Windows 10/11 测试机完成 docs/G8.0.5_WINDOWS_ACCEPTANCE.md 剩余项（Windows 10 构建、真实 DPI 切换与分辨率矩阵）。
3. P2：准备正式发布候选（G9），需要用户提供代码签名证书。

L1/L2 证据不得代替 L3 Windows 构建与 L4 Windows 实机验收；当前未通过 G8.1 完整验收，不得宣布正式交付。