# C Drive Master — 下一开发端接续任务

你是 C Drive Master 项目的开发执行端。先完整读取 START-HERE.md，再读取 PROJECT_CHARTER.md、DEVELOPMENT_RULES.md、STATUS.md、docs/ROADMAP.md、docs/G8.0.5_RELEASE_NOTES.md 和 docs/G8.0.5_WINDOWS_ACCEPTANCE.md。不要依赖旧聊天，不要要求用户重新介绍项目。

## 第一任务：Windows 实机交付验收
当前不要先增加新功能。优先使用可恢复的 Windows 10 x64 和 Windows 11 x64 测试环境：
1. 执行 `packaging/windows/build_windows.ps1` 完整构建。
2. 核验主程序与独立安全瘦身中心 EXE。
3. 生成便携 ZIP 与 SHA-256。
4. 安装 Inno Setup 并生成安装包。
5. 执行安装、首次启动、升级、卸载和数据保留测试。
6. 按 DPI/分辨率矩阵检查界面。
7. 使用测试账户和测试目录验证清理预览、占用文件、部分失败、空间测量和历史账本。
8. 在可恢复环境中分别验证休眠、虚拟内存、系统还原/卷影副本；禁止在用户生产电脑直接试验。

## 必须交付
- Windows 版本、Build、架构、Python 版本和权限状态。
- 构建日志、测试日志、EXE/安装包大小和 SHA-256。
- 安装/升级/卸载记录。
- 失败复现步骤、日志、修复 commit 和回归结果。
- 更新 STATUS、CHANGELOG、ROADMAP、版本说明及哈希清单。

## 禁止事项
- 不得把本项目放回 Natural Stone Studio 仓库。
- 不得把自动化测试说成 Windows 实机通过。
- 不得擅自永久删除文件、关闭休眠、修改虚拟内存、删除还原点或卷影副本。
- 不得把逻辑删除量等同真实释放空间。
- 不得覆盖用户报告、隔离区和迁移备份。
- 无真实 Windows 证据不得发布正式版。

## 完成定义
Windows 10/11 构建、安装、启动、升级、卸载、关键清理和系统治理安全测试均有可复核证据；未通过项明确列出。用户只负责最终使用体验验收，技术判断由开发端负责。
