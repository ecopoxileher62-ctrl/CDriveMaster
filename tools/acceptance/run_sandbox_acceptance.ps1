<#
    Starts the Windows Sandbox that runs the disposable acceptance session and
    waits for the evidence to appear in the mapped host folder.

    The sandbox is closed automatically once the evidence is collected, which
    discards every change made inside it.

    Usage:
      powershell -ExecutionPolicy Bypass -File tools\acceptance\run_sandbox_acceptance.ps1
#>
[CmdletBinding()]
param(
    [string]$Repo = "",
    [int]$TimeoutMinutes = 60,
    [switch]$KeepOpen
)
$ErrorActionPreference = "Continue"
if (-not $Repo) {
    # tools\acceptance -> tools -> repository root
    $Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$Repo = (Resolve-Path $Repo).Path
$wsb = Join-Path $Repo "tools\acceptance\cdm-acceptance.wsb"
if (-not (Test-Path $wsb)) {
    throw "Sandbox configuration not found: $wsb"
}
$out = Join-Path $Repo "docs\sandbox"
New-Item -ItemType Directory -Force $out | Out-Null
$marker = Join-Path $out "summary.json"
if (Test-Path $marker) { Remove-Item $marker -Force }

$sandboxExe = "$env:SystemRoot\System32\WindowsSandbox.exe"
if (-not (Test-Path $sandboxExe)) {
    throw "Windows Sandbox is not installed. Enable it with: Enable-WindowsOptionalFeature -Online -FeatureName Containers-DisposableClientVM -All"
}

Write-Host "starting the sandbox with $wsb"
$process = Start-Process -FilePath $sandboxExe -ArgumentList "`"$wsb`"" -PassThru

function Test-SandboxRunning {
    # The WindowsSandbox.exe launcher hands the session over to
    # WindowsSandboxServer.exe and exits straight away, so the launcher handle
    # alone says nothing about the session state.
    if (Get-Process -Name "WindowsSandboxServer" -ErrorAction SilentlyContinue) { return $true }
    if (Get-Process -Name "vmmemWindowsSandbox" -ErrorAction SilentlyContinue) { return $true }
    return $false
}

$deadline = (Get-Date).AddMinutes($TimeoutMinutes)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 20
    if (Test-Path $marker) {
        Write-Host "evidence collected in $out"
        if (-not $KeepOpen) {
            Get-Process -Name "WindowsSandbox", "WindowsSandboxServer", "vmmemWindowsSandbox" `
                -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            Write-Host "sandbox closed; every change inside it was discarded"
        }
        Get-ChildItem $out | Select-Object Name, Length | Format-Table -AutoSize
        exit 0
    }
    if (-not (Test-SandboxRunning)) {
        Write-Host "the sandbox session ended before the evidence was written"
        exit 1
    }
    Write-Host ("waiting for the sandbox evidence... {0}" -f (Get-Date -Format "HH:mm:ss"))
}
Write-Host "timeout reached; the sandbox is still running, close it manually if needed"
exit 2
