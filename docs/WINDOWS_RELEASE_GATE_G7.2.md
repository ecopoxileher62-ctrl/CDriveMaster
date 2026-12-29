# Windows 10/11 Release Gate — G7.2

This source package contains the Windows build recipe. It does **not** contain a built
Windows executable or a signed installer because the current development runner is Linux.

## Build on Windows

Requirements:
- Windows 10 22H2 or Windows 11 x64
- Python 3.11+ x64 with Tkinter
- PowerShell 5.1+ or PowerShell 7
- Inno Setup 6 (optional; portable ZIP can be built without it)

From the project root, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1
```

Artifacts are written under `dist/`:
- `CDriveMaster-<version>-Windows-x64-Portable.zip`
- `CDriveMaster-<version>-Windows-x64-Setup.exe` when Inno Setup is installed

## Mandatory smoke tests before release

1. Install and launch as a standard user; confirm the app does not demand elevation at startup.
2. Run read-only scan on a non-system test folder and on C:; confirm progress and error handling.
3. Export and reopen JSON reports.
4. Verify persistent ledger/history paths are writable under the current user profile.
5. Exercise system-operation buttons without confirmation and confirm they do not execute.
6. Confirm explicit elevation/confirmation is requested only for the selected system action.
7. Test hibernation plan only; do not toggle hibernation on a production workstation for packaging acceptance.
8. Test pagefile plan and rollback documentation; do not change pagefile on a production workstation.
9. Test restore-point inventory and recovery environment reporting.
10. Uninstall; verify user reports, ledger, quarantine and backup data are not deleted.

## Release blockers

- Any automatic destructive operation without item-level confirmation.
- Any missing/invalid backup manifest or failed hash verification.
- Any UI hang or unhandled exception during scan.
- Any claim of reclaimed space without before/after volume measurement.
- Any Windows 10/11 compatibility failure.

Do not label the build production-ready until this checklist is signed off on real Windows hardware.
