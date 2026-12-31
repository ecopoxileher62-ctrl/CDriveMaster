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
