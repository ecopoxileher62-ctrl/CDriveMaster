# 同步报告 — 2026-12-30（C Drive Master 0.10.5 / G8.2）

仓库：https://github.com/ecopoxileher62-ctrl/CDriveMaster
本轮提交：`d1ae751`（G8.2 功能与证据）、`db98ab2`（G8.4 L4 实机与三项真实缺陷修复）、`b15082a`（Inno Setup 构建与安装/升级/卸载链路）。
分支：`main`，工作树干净，已推送 origin/main。

## 一、远端状态

| 项目 | 值 |
|---|---|
| 远端 main HEAD | `d1ae751` |
| 本轮起点的已知提交 | `db98ab2`（已核实为远端 main 上一有效提交） |
| 版本 | 0.10.5 |
| 自动化回归 | 554 passed / 4 skipped / 0 failed |
| L4 实机套件 | 6/6 PASS（真实命令、真实卷、真实 EXE） |
| 安装链路套件 | 17/17 PASS（安装 0.10.5 → 覆盖升级 0.10.6 → 卸载 → 用户数据保护） |
| G8.2/G8.3 隔离套件 | 13/13 PASS（需无沙箱运行，沙箱批量删除门禁会中断临时目录清理） |

## 二、本轮变更摘要

1. 新增系统级只读能力：`analysis/restore_points.py`（还原点识别与保留建议）、`analysis/vss_storage.py`（卷影存储占用解析 + WinRE/OEM 恢复分区保护）。
2. 界面新增「系统治理 → 恢复能力现状（只读，不会改动系统）」面板。
3. 普通用户 + 中文用户名实机验收脚本 `tools/acceptance/l4_standard_user_acceptance.ps1` 与实测结果（安装 → 启动 → 覆盖升级 → 卸载 → 数据保护）。
4. G8.4 三项真实缺陷修复（界面裁切、超长路径、关闭 Tcl 报错）与 14 项回归测试。
5. 交付物：`docs/G8.2_WINDOWS_ACCEPTANCE_REPORT.md`、`docs/G8.2_SYSTEM_CORE_FUNCTION_REPORT.md`、`docs/G8.2_CLEANUP_SAFETY_LOOP_REPORT.md`、`docs/G8.2_DELIVERY_INDEX.md`；证据在 `docs/evidence/` 与 `docs/l4-evidence/`。

## 三、产物 SHA-256（本轮重建）

```
a337db21df451814dcc4160a9219aa82892054f6f5b5b6a0a50830246792d01c  CDriveMaster-0.10.5-Windows-x64-Portable.zip
e6c468e899c5ec8532583b0156af313f23cdba7ce8bb267e1f1e5169060b9ebd  CDriveMaster-0.10.5-Windows-x64-Setup.exe
```

## 四、仍未验收（不得标记为通过）

Windows 10 x64 构建与运行、真实显示器 DPI 切换与多分辨率矩阵、高影响系统治理真实变更（生产机未执行）、普通用户下的系统级写入功能、安装包代码签名。详见 `docs/G8.2_DELIVERY_INDEX.md` 第三节。

## 五、接续建议

1. 在 Windows 10 x64 或虚拟机中执行 `packaging/windows/build_windows.ps1` 并复用 `tools/acceptance/l4_live_acceptance.py`、`tools/acceptance/windows_installer_acceptance.py`、`tools/acceptance/l4_standard_user_acceptance.ps1` 取证。
2. 在带快照的虚拟机中按 `docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.json` 的 `planned_actions` 逐项验证高影响系统治理，并记录回退结果。
3. 准备代码签名与 G9 发布候选。
