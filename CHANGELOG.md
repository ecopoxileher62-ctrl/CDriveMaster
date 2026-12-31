# Changelog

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


## 0.10.5 — G8.5 Win10 引导链路打通到 Windows Setup，guest harness 全面修复
- **Windows Setup 真的跑起来了**：改用 **QEMU + EDK2 参考固件（OVMF）** 后，Hyper-V 固件与介质之间的纠缠被分开。OVMF 明确报告微软原介质引导 `Time out`、自建介质 `No bootable option`（UDF 树里没有 El Torito Boot Record），而**从引导磁盘 + 通用引导器启动成功**，Setup 依次出现语言选择、`Install now`、许可条款、安装类型，进度到 `1 Collecting information / 2 Installing Windows`。
- **修正的六处真实缺陷**：OVMF 变量存储区被填成了引导代码（改为同尺寸空白区）；引导器版本与被装版本不匹配（从 `install.wim` 用 7-Zip 取 10.0.19041.1266 那一份）；答案文件缺 `<ProductKey>`（Setup 明确报错 `Windows cannot read the <ProductKey> setting`）；答案文件放在介质根目录不被应用（改用 **wimlib** 注入 `boot.wim` 的 `Windows\Panther\`）；缺 `<InstallFrom>`/`<InstallTo>`（补 `/IMAGE/INDEX` 与 `DiskID 1 / PartitionID 1`）；BCD 的 `timeout 30` 会让引导器停在启动菜单（置 0）。
- **调试手段是突破**：Hyper-V 的虚拟机屏幕无法读取、固件控制台也不写串口；QEMU monitor 的 `screendump` 把纯黑屏变成可读的错误信息。新增 `qemu_guest.ps1`、`qemu_screen_dump.py`、`screen_dump_to_png.py`。
- **介质引导诊断工具化**：`inspect_iso_boot.py` 读出介质的 El Torito 与 UDF 引导结构并给出判定；`build_uefi_media.py` 自建带 EFI El Torito 记录（媒体类型与平台 id 均为 239、catalog 指针与 0x55AA 签名按规范补齐）的可引导介质。
- **harness 的 8 处真实缺陷全部修复**：应答文件名（Setup 只认 `autounattend.xml`）、应答介质挂载时机、分区 Size 单位、缺失的 guest 解释器导致套件静默跳过、并发互抢磁盘、命令通道探测会阻塞 15 分钟（改为 `Wait-Job -Timeout` 限时）、安装目标分区靠猜、`<InstallFrom>`/`<InstallTo>` 缺失。新增 `package_guest_python.ps1` 与 `harness.lock` 互斥锁。
- 回归 **595 passed / 4 skipped / 0 failed**，新增 25 项契约测试。

## 0.10.5 — G8.4 签名链路跑通、DPI 实测与 Windows 10 环境
- **代码签名链路完整跑通**：安装包与两个 EXE 已签名并带 DigiCert 时间戳。把证书装入受信任根后三个产物状态均为 **Valid**。此前显示的 `UnknownError` 并不表示签名缺失——签名已嵌入文件，只是自签名发行者不在任何受信任根中；换成受信任机构签发的证书即可对外分发，构建与签名代码无需改动。新增 `tools/acceptance/selfsign_release.ps1` 与 `tools/acceptance/verify_signing_trust.ps1`，证据 `docs/evidence/signing/`。
- **DPI 验收改为测量真实值**：每个缩放级别启动一个全新进程，读取系统实际给出的 DPI，报告同时写明请求值与实测值。宿主与沙箱内实测 DPI 恒为 96，因为 Windows 11 忽略注册表缩放值，真正的缩放由显示驱动决定，而本机 NVIDIA 驱动不通过标准 Win32 显示接口暴露该设置。新增 `tools/acceptance/display_capability_probe.py` 供任意机器自检该能力。
- **新增嵌套标签页裁切检查**：四种窗口宽度下逐个切换内层标签页，比较所需高度与实际高度，4/4 PASS 无裁切。
- **Windows 10 镜像已获取并校验**（21H2 x64 企业评估版，SHA-256 `69efac1df9ec8066341d8c9b62297ddece0e6b805533fdb6dd66bc8034fba27a`），下载脚本入库 `release/0.10.5/windows10-media/`。该镜像无 El Torito UEFI 引导记录，Gen2 客户机无法从它启动；已定位并修正 harness 的 7 个真实缺陷：不存在的 `Add-VMDvd` cmdlet（实际为 `Add-VMDvdDrive`）、第二块数据盘占用唯一 DVD 槽位、`Set-VMFirmware -EnableSecureBootTemplate` 参数不存在、`Get-VMController` 应为 `Get-VMScsiController`、仓库路径多退一层导致应答介质找不到、应答 ISO 缺 Joliet 路径致 Windows 挂载后看不到文件、引导顺序未把安装介质提到最前。应答文件介质改由 `tools/acceptance/build_answer_media.py` 生成。
- 沙箱内（Windows 11 企业版 26100）完整验证：安装链路 17/17、GUI 尺寸矩阵 9/9、长路径 7/7、DPI 布局 8/8、标签页裁切 4/4、L4 5 PASS / 1 SKIPPED；高影响治理的分页文件、还原点、卷影配额三项真实变更并回退通过；签名信任链三个产物全部 Valid。
- 回归 **570 passed / 4 skipped / 0 failed**。阶段报告 `docs/G8.4_STAGE_REPORT.md`。

## 0.10.5 — G8.3.7 高影响系统治理沙箱实机验收
- **Windows Sandbox 已在宿主启用并完成一次完整隔离验收**：沙箱内真实执行休眠/分页文件/还原点/卷影配额的前后对照与回退，销毁沙箱即回滚，生产机全程未受影响。原始证据在 `docs/sandbox/`，报告 `docs/G8.3.3_SANDBOX_HIGH_IMPACT_REPORT.md`。
- **分页文件**：系统托管 → 显式配置（`InitialSize=2048/MaximumSize=4096`）→ 回退系统托管，三项校验全部通过。
- **系统还原点**：`Checkpoint-Computer` 真实创建 1 个（0 → 1）。
- **卷影副本配额**：C: 最大配额 4,284,229,878 → 8,568,459,756 → 回退 4,284,229,878 字节，两条 `vssadmin resize` 均返回 `Successfully resized`。
- **休眠**：沙箱固件不支持休眠，如实标记为不适用，未当作通过。
- 沙箱内同时通过：安装链路 **17/17**、GUI 尺寸矩阵 **9/9**、长路径内容 **7/7**、L4 实机 **5 PASS / 1 SKIPPED**（跨卷清理因沙箱只有单卷）。
- **真实缺陷修复（影响产品）**：`analysis/vss_storage.py` 的卷头正则只识别 `Volume:`/`卷:`，而英文 Windows 实际输出为 `For volume: (C:)` —— 英文系统上卷影副本占用与配额完全读不出来。已修复并新增 3 项中英文回归测试。
- 其余修复：验证脚本的 `Set-CimInstance` 参数形式与 `UInt32` 类型转换、`vssadmin /maxsize=` 缺单位后缀、休眠支持性判定只认英文、卷影配额把命令失败当通过、L4 套件无单用例超时、诊断状态断言过严、宿主脚本误判沙箱生死、安装器参数被当单串传递、沙箱内安装 Python 过慢。
- 回归 **570 passed / 4 skipped / 0 failed**。

## 0.10.5 — G8.3.6 沙箱容器链路诊断与加固
- 诊断并记录 Windows Sandbox 真实失败原因：`0x80700003 系统找不到可启动的容器`，宿主 `Containers` 功能原本为 `Disabled`。已启用该功能；容器执行服务 `cexecsvc` 需一次重启后由系统注册并启动。
- 加固沙箱验收脚本：优先用 `curl.exe` 取 Python 安装包（此前 `Invoke-WebRequest` 在沙箱内静默失败导致流程中止），失败时依次回退 `Invoke-WebRequest` 与 `winget`，每一步失败原因写入 `sandbox.log`，并在无 Python 时输出网络探测结果；修复数组尾随逗号造成的 PowerShell 5.1 语法错误。
- 宿主重启后复验：回归 567 passed / 4 skipped，L4 实机 6/6，无回归。

## 0.10.5 — G8.3.5 隔离验收环境落地与两处真实缺陷修复
- 宿主已启用 **Hyper-V** 与 **Windows Sandbox**（均 `Enabled`，需重启一次生效）。新增沙箱验收链路：`cdm-acceptance.wsb`（映射仓库 + 登录自动执行）、`sandbox_runner.ps1`（沙箱内自动装 Python、跑四套验收、执行高影响验证并回写证据）、`run_sandbox_acceptance.ps1`（宿主启动沙箱、等证据、自动关闭以丢弃全部沙箱内变更）。
- 新增 `tools/acceptance/windows10_vm_harness.ps1`：Hyper-V Gen2 客户机无人值守安装（自带 unattend 应答）→ 三套验收 → 创建检查点 → 高影响变更与回退 → 证据回传宿主。
- **真实缺陷修复（脚本编码）**：`tools/acceptance/*.ps1` 全部改为 UTF-8 with BOM。Windows PowerShell 5.1 把无 BOM 文件按 ANSI 读取，导致含中文正则的高影响脚本语法损坏（实测无法解析）；现已有回归守卫。
- **真实缺陷修复（长时间挂起）**：DISM 组件存储只读分析超时上限由 1800 秒收紧到 120 秒，超时返回明确说明；此前在系统待重启状态下会让界面与自动化测试挂住十余分钟。相关测试不再依赖真实系统状态。
- 0.10.6 升级测试包入库 `release/0.10.5/upgrade/`（SHA-256 `09f6907b6b170aee0b9ba3adfa0f38f5d707ab48e5519fac822610a1d9f37ac28`），安装链路套件在没有 Inno Setup 编译器时自动复用（17/17 PASS）。
- 回归 **567 passed / 4 skipped / 0 failed**。

## 0.10.5 — G8.3.4 长路径内容闭环与虚拟化验收准备
- **真实缺陷修复**：重复文件检测在超过 260 字符的路径下直接抛 `FileNotFoundError`（`resolve(strict=True)`、`is_dir()`、`stat()` 三个调用都不支持长路径），深层目录中的重复文件因此既查不出也不会报错。改为长路径安全实现后，714 字符路径下正确检出重复组且 `hash_errors` 为空。
- 新增 `tools/acceptance/long_path_content_verification.py`：**7/7 PASS**，在 `LongPathsEnabled=0` 的真实机器上验证 stat、内容读取、SHA-256、复制、目录遍历与重复检测，普通 Win32 路径按预期失败。
- 新增 `tools/acceptance/windows10_vm_harness.ps1`：Hyper-V 全自动 Windows 10 x64 验收 harness（无人值守应答 → Gen2 VM → 装 Python → 传源码 → 三套验收 → 检查点 → 高影响变更与回退 → 证据回传），应答文件 XML 与脚本语法均纳入回归。
- 新增 `tools/acceptance/dpi_user_assisted_evidence.ps1`：用户在系统设置改真实显示缩放并重新登录后跑一条命令即产出真实 DPI 证据。
- 回归 **563 passed / 4 skipped / 0 failed**（新增 6 项）。
- 阻断：Windows 10 ISO 无法自动获取（微软页面为 JS 动态渲染，fwlink 在本网络被 bing 重定向）；Hyper-V 仍为 `Disabled`，启用需重启。

## 0.10.5 — G8.3 最终实机验收与交付可恢复性验证
- **远端可恢复性实测**：干净 clone 后 `sha256sum -c SHA256SUMS.txt` 两项 OK；新增 `tools/acceptance/release_package_smoke.py`（解压便携包并真实启动主程序与清理中心）**13/13 PASS** 与 `tools/acceptance/bootstrap_check.py`（接续自检：文档、脚本、树一致、源码导入、发布包）**7/7 PASS**，证明其他开发端仅凭 GitHub 即可恢复全部成果。
- **真实窗口尺寸矩阵**：新增 `tools/acceptance/gui_interaction_matrix.py`，在 1366×768 / 1920×1080 / 2560×1440 真实窗口下验证内容可达、按钮在窗口内、命令链路可触发，**9/9 PASS**；证据类型明确区分（窗口尺寸与系统 DPI 真实；按钮为程序内事件派发，因本会话无交互输入队列）。
- **代码签名流程自动化**：构建脚本支持 `-SignPfx/-SignPassword/-TimestampUrl`，签名后强制校验 `Get-AuthenticodeSignature` 为 `Valid` 且含时间戳证书，否则构建失败；新增 `tools/acceptance/code_signing_status.py` 直接读 PE 证书目录交叉核对，真实报告 3 个产物均 `NotSigned`、`signtool NOT_FOUND`，未伪造签名状态。
- 文件树统计口径统一：源码 87 / 测试 111 / 验收工具 8 / 打包 7 / 发布包 3 / 文档与证据 40 / 根目录 31，合计 287；此前 276 为提交前工作树计数。
- 环境阻断取证：Hyper-V `Disabled`、`HypervisorPresent=False`、无第三方虚拟机、BIOS 支持虚拟化、单显示器 1920×1080 @100%。
- 交付：`docs/G8.3_ACCEPTANCE_REPORT.md`（通过 / 未通过 / 未测试 / 环境阻断四分类）、`docs/G8.3_TEST_ENVIRONMENT_REQUIREMENTS.md`（最小环境规格与一键验收命令）。
- 回归维持 **556 passed / 4 skipped / 0 failed**；仍未验收 Windows 10、真实 DPI 切换矩阵与高影响系统治理真实变更。

## 0.10.5 — G8.3 交付包发布与 Windows 版本资源修复
- **发布包入库**：新增 `release/0.10.5/`，包含安装包、便携包与完整 SHA-256 清单（`sha256sum -c` 可校验），其他开发端 clone 后即可取回同一构建产物。
- **真实缺陷修复**：两个 EXE 此前没有任何 Windows 版本资源（属性页与安装器无法识别版本）。新增 `packaging/windows/version_info.txt` 与 `version_info_cleanupcenter.txt`，重建后 `FileVersion`/`ProductVersion` 均为 0.10.5；`build_windows.ps1` 在版本资源与 `pyproject.toml` 不一致时直接拒绝打包。
- 新增 `tools/acceptance/delivery_package_verification.py`：**15/15 PASS**，覆盖发布包完整性、清单一致、文件名/版本号一致、ZIP 内容与源码可导入。
- 新增 `tools/acceptance/g83_high_impact_live_verification.ps1`：在带快照的测试机内按“记录 → 变更 → 复核 → 回退 → 验证回退”验证休眠、分页文件、还原点与卷影配额，并只读核对 WinRE/OEM 恢复分区。
- 新增 `tools/acceptance/capture_governance_panel.py`，产出真实界面证据 `docs/l4-evidence/system-governance.png`（恢复能力只读面板与真实读取结果）。
- 回归 **556 passed / 4 skipped / 0 failed**；安装链路 17/17 PASS；阶段报告 `docs/G8.3_STAGE_REPORT.md`。
- 仍未验收：Windows 10、真实 DPI 切换矩阵、高影响系统治理真实变更、安装包代码签名。

## 0.10.5 — G8.2 系统级核心功能补齐与普通用户实机验收
- **新增只读能力**：`analysis/restore_points.py` 只读列出系统还原点并给出保留建议（工具不删除还原点，Windows 无受支持的删除接口）；`analysis/vss_storage.py` 解析 `vssadmin list shadowstorage`（中英文输出）给出每卷已用/分配/上限，并读取分区表识别 WinRE/OEM 恢复分区，标记为 `protected`、不列为可回收，附微软官方风险提示。
- **界面新增**「系统治理 → 恢复能力现状（只读，不会改动系统）」面板：一次点击读取还原点与卷影占用，用日常语言说明，不要求用户理解底层技术。
- **普通用户 + 中文用户名全链路实测通过**：新建本地标准用户实测安装 0.10.5 → GUI 启动 → 覆盖升级 0.10.6 → 卸载；程序文件、快捷方式与卸载注册表项正确清理，用户数据 SHA-256 全程不变；验收后测试账户与 profile 已清理。
- 新增 13 项回归测试（只读检查 9 + 界面 4）；全量回归 **554 passed / 4 skipped / 0 failed**；L4 实机 6/6、安装链路 17/17、G8.2/G8.3 隔离 13/13（无沙箱）全部通过。
- 重建产物：便携 ZIP SHA-256 `a337db21df451814dcc4160a9219aa82892054f6f5b5b6a0a50830246792d01c`；安装包 SHA-256 `e6c468e899c5ec8532583b0156af313f23cdba7ce8bb267e1f1e5169060b9ebd`。
- 交付物：`docs/G8.2_WINDOWS_ACCEPTANCE_REPORT.md`、`docs/G8.2_SYSTEM_CORE_FUNCTION_REPORT.md`、`docs/G8.2_CLEANUP_SAFETY_LOOP_REPORT.md`、`docs/G8.2_DELIVERY_INDEX.md`。
- 仍未验收：Windows 10、真实 DPI 切换矩阵、高影响系统治理真实变更；不得宣称完整 L4 通过。

## 0.10.5 — G8.4 L4 实机验收与三项真实缺陷修复
- **界面真实缺陷修复**：主窗口固定 `1120x760`，而内容自然请求尺寸在 100% 缩放下已达 `1407x1325`，用户看不到底部内容。改为内容区滚动容器（垂直+水平滚动条）+ 窗口尺寸按内容与屏幕工作区自适应（实测 100% → `1455x940`，200% → `1840x940`，内容全部可达），并随窗口宽度重排文本换行。
- **长路径真实缺陷修复**：`LongPathsEnabled=0` 时 >260 字符路径的 `mkdir/stat/scandir` 全部抛 `FileNotFoundError`（实测 703 字符），深层用户目录会被整片跳过。新增 `src/cdrivemaster/windows_paths.py`（扩展路径、stat/lstat、scandir、目录创建、重解析点判定），接入 `platform_stat` 与 `scanner`、`analysis/inventory`、`analysis/temp_cleaner`、`analysis/duplicates`、`analysis/ntfs_compression`；普通路径优先，Win32 拒绝时才回退扩展路径。
- **关闭噪声修复**：窗口销毁后残留 `after` 回调导致 `invalid command name`；新增 `WM_DELETE_WINDOW` 处理与幂等 `shutdown()`，真实 EXE 经 WM_CLOSE 退出码 0 且无错误输出。
- 新增 L4 实机验收套件 `tools/acceptance/l4_live_acceptance.py`：**6/6 PASS**，真实命令、真实卷级净变化（3,145,728 字节实测）、真实恢复与 SHA-256 校验、真实长路径、真实窗口枚举/截图/关闭、真实缩放可达性。
- 新增 14 项回归测试（`tests/test_windows_paths.py`、`tests/test_gui_responsive_layout.py`、`tests/test_l4_acceptance_harness.py`）；全量回归 **541 passed / 4 skipped / 0 failed**；隔离套件 13/13 PASS。
- 重建产物：便携 ZIP SHA-256 `401e4882f4ce48b9ee064c22132fd2e58cb6c3d75037dfaf3f3ecdc26bf1d101`；安装包 SHA-256 `1ba30dc6e7e80b20736cd9824747bbb099121b2de1bbd04838f09721ad6c7452`。
- 证据：`docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.md`、`docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.json`、`docs/l4-evidence/l4_gui_window.png`。
- 仍未验收：Windows 10、真实显示器 DPI 切换与分辨率矩阵、普通用户账户安装、高影响系统治理真实变更；不得宣称完整 L4 通过或正式发布。

## 0.10.5 — G8.1 Inno Setup 完整构建与安装/升级/卸载链路
- 纠正前次误判：Inno Setup 7.1.1 安装 ExitCode=4 系已有实例触发 EAbort，非安全策略拦截；静默安装 `ISCC.exe` EXIT=0。
- 完整执行 `packaging/windows/build_windows.ps1` EXIT=0：`unittest discover` **531 passed / 4 skipped**；便携 ZIP SHA-256 `f0f590be0252ec606d6d3b5f620a9717163789ead762d87e0d09ee616d79c302`；安装包 `CDriveMaster-0.10.5-Windows-x64-Setup.exe` SHA-256 `eba2eb5f22fa3130ba40601821a64f6f116642c0142aec6e27987215fe3a5637`（sidecar 一致）。
- 新增可复用隔离验收套件 `tools/acceptance/windows_installer_acceptance.py`：**17/17 PASS**，真实 Setup.exe 静默安装 0.10.5、同 AppId 覆盖升级 0.10.6、静默卸载；核验程序文件、开始菜单快捷方式、卸载注册表版本、安装后两个 EXE 启动、用户数据与安装目录内用户文件 SHA-256 全链路保留。
- 证据：`docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.md`、`docs/G8.1_INSTALLER_ACCEPTANCE_REPORT.json`、`docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md`。
- Windows 10 构建、真实 DPI/分辨率矩阵、长路径与生产环境高影响系统操作仍未验收；G8.1 完整 L4 未通过。

## 0.10.5 — G8.2 / G8.3 隔离验收与高影响操作可追溯性修复
- **真实缺陷修复**：`vss_quota`、`system_actions`、`windows_component_store` 三个高影响系统变更入口补齐系统变更日志（PREPARED/COMPLETED/INTERRUPTED，SHA-256 完整性校验），并在最终记录保留确认短语与不可逆标记；组件存储清理超时/启动失败改为结构化返回。
- **风险披露修复**：VSS 配额计划新增 `windows_may_remove_shadow_copies`、`reversible_by_tool` 与 `irreversible_warning`，明示 Windows 官方关于调整卷影副本存储关联大小可能导致已有卷影副本消失的警告。
- 新增可复用隔离验收套件 `tools/acceptance/g82_g83_isolated_acceptance.py`：13/13 PASS，覆盖空间测量与账本、占用/确认门禁、删除失败回滚、中断恢复、同卷隔离、休眠/模式/分页/还原点/VSS/DISM 安全门（mock 命令）、5 项只读诊断与 100–200% 模拟缩放布局构造。
- 全量回归：**527 passed / 4 skipped / 0 failed**（新增 6 项回归测试）。
- 证据：`docs/G8.2_G8.3_ISOLATED_ACCEPTANCE_REPORT.md`、`docs/G8.2_G8.3_DEFECT_LIST.md`。
- 安装包链路、Windows 10 构建、真实 DPI 矩阵与生产机高影响系统操作仍未验收；不得宣称 G8.1/G8.2/G8.3 完整 L4 通过。

## 0.10.5 — G8.1 隔离验收与 DPI 修复
- **真实打包缺陷修复**：两个 Windows EXE 内嵌 manifest 未声明 DPI 感知；新增 `packaging/windows/cdm_windows.manifest`（PerMonitorV2 / PerMonitor / dpiAware=true/pm / longPathAware），两份 spec 引用并新增回归测试；重建后便携 ZIP SHA-256 为 `218e21f67d22bc6e33bdc3fe7f3558f3f1d6c01e675057aa1f3a687cd70873ac`。
- 隔离可恢复环境端到端验收 4/4 PASS：跨卷缓存备份与源清理、逻辑删除量与卷级净变化分开测量、删除失败回滚、中断恢复冲突阻断、同卷隔离与不覆盖恢复、中文/空格/深层路径启动。
- 便携 ZIP 完整解压（1909 条目）并启动两个 EXE 通过；pytest 521 passed / 4 skipped / 0 failed。
- 证据：`docs/G8.1_ISOLATED_ACCEPTANCE_REPORT.md`、`docs/G8.1_WINDOWS_ACCEPTANCE_PROGRESS.md`。
- 当时安装包编译受阻（后续条目已纠正误判并跑通）；Windows 10、真实 DPI/分辨率矩阵与高影响系统治理实机验收仍未完成。

## 0.10.5 — G8.0.7 / G8.1 进度
- **真实缺陷修复**：Windows 上 `DirEntry.stat()` 不返回 `st_nlink/st_dev/st_ino`，导致缓存清理把所有普通文件误判为硬链接并拒绝执行、查重与扫描硬链接去重失效；新增 `platform_stat.entry_stat()` 并接入 6 个模块。
- **Windows 构建修复**：`build_windows.ps1` 解释器探测、项目根目录计算、PowerShell 5.1 错误处理与中文启动脚本复制；两份 PyInstaller spec 改为基于 `SPECPATH` 解析路径。
- **只读诊断修复**：`windows_system.py` Windows Update 下载缓存统计过滤目录，5 项只读诊断全部 OK。
- **测试环境假设修复**：保护目录临时路径（`tests/support_paths.py`）、Windows cmd shim、POSIX 分支 patch、服务查询桩；未删除测试、未降低断言。
- Windows 11 x64 便携版构建成功，主程序与安全瘦身中心 EXE 启动冒烟通过；回归测试 520 passed / 4 skipped / 0 failed。
- Windows 10、Inno Setup 安装包、升级/卸载、DPI/路径矩阵与真实清理高影响验收仍未完成。

## 0.10.5 — G8.0.6
- 修正 Inno Setup 安装后主程序与安全瘦身中心快捷方式的 WorkingDir，统一指向 {app}，不再错误指向用户文档目录。
- 新增安装配置回归测试，覆盖快捷方式工作目录与卸载用户数据保护规则。
- 开发环境全套自动化测试 524 项通过（隔离临时 HOME/LOCALAPPDATA）。
- Windows EXE、安装包和 Windows 10/11 实机验收仍未完成。

## 0.10.4 — G8.0.5
- 加固 Windows 10/11 x64 构建前置检查、Tkinter 检查和运行环境自检。
- 构建前运行自动化测试；构建后核验主程序与独立清理中心 EXE。
- 便携 ZIP 生成 SHA-256 sidecar。
- 默认要求 Inno Setup 生成安装包；显式 -SkipInstaller 才跳过安装包。
- 对齐项目版本、安装脚本 fallback 版本和启动脚本 Python 版本。
- 新增 Windows 10/11 实机验收清单。
- 开发环境 522 项自动化测试通过；Windows 实机验收尚未完成。

## 0.10.3 — G8.0.4
- 新增清理历史中心、关键词/状态/日期筛选和历史 JSON 导出。
- 分开显示逻辑删除量与卷级实测净变化。

## 0.10.2 — G8.0.3
- 统一清理结果报告，写入空间账本，支持幂等去重与导出。

## 0.10.1 — G8.0.2
- 临时文件清理新增逐候选进度反馈和异常隔离。

## 0.10.0 — G8.0.1
- 清理预览、执行安全门与结果反馈持续完善。
