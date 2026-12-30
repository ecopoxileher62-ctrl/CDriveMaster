<#
    Runs inside the Windows Sandbox session.

    The sandbox is disposable: every change made here disappears when the
    sandbox is closed, which is exactly the reversible environment the high
    impact governance verification needs.  Results are written into the mapped
    host folder so the host can pick them up.
#>
$ErrorActionPreference = "Continue"
$repo = "C:\cdm"
$out = Join-Path $repo "docs\sandbox"
New-Item -ItemType Directory -Force $out | Out-Null

function Write-Log([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message
    Add-Content -Path (Join-Path $out "sandbox.log") -Value $line
    Write-Host $line
}

Write-Log "sandbox acceptance started"

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) {
    Write-Log "installing Python inside the sandbox"
    $installer = Join-Path $env:TEMP "python-installer.exe"
    try {
        & curl.exe -L --fail --silent --show-error --max-time 900 `
            -o $installer "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
        if ((Test-Path $installer) -and ((Get-Item $installer).Length -gt 1000000)) {
            Write-Log ("downloaded {0} bytes with curl" -f (Get-Item $installer).Length)
        } else {
            Write-Log "curl download did not produce a usable file"
            Remove-Item $installer -Force -ErrorAction SilentlyContinue
        }
    } catch {
        Write-Log ("curl failed: " + $_.Exception.Message)
    }
    if (-not (Test-Path $installer)) {
        try {
            Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" `
                -OutFile $installer -UseBasicParsing -TimeoutSec 600
            Write-Log ("downloaded {0} bytes with Invoke-WebRequest" -f (Get-Item $installer).Length)
        } catch {
            Write-Log ("download failed: " + $_.Exception.Message)
            Write-Log "falling back to winget"
            try {
                winget install --id Python.Python.3.12 -e --silent --accept-package-agreements `
                    --accept-source-agreements 2>&1 | Out-Null
            } catch {
                Write-Log ("winget failed: " + $_.Exception.Message)
            }
        }
    }
    if (Test-Path $installer) {
        try {
            Start-Process $installer -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0" -Wait
            Write-Log "installer finished"
        } catch {
            Write-Log ("installer failed: " + $_.Exception.Message)
        }
    }
    foreach ($candidate in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files (x86)\Python312\python.exe"
    )) {
        if (Test-Path $candidate) { $python = $candidate; break }
    }
    if (-not $python) {
        $python = (Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Recurse -Filter python.exe `
            -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
    }
}
if (-not $python) {
    Write-Log "python is unavailable; aborting"
    Write-Log ("network probe: " + (try { (Invoke-WebRequest -Uri "https://www.python.org" -UseBasicParsing -TimeoutSec 30).StatusCode } catch { "failed: " + $_.Exception.Message }))
    exit 1
}
Write-Log "python: $python"

$env:PYTHONPATH = Join-Path $repo "src"
Set-Location $repo

foreach ($suite in @(
    "l4_live_acceptance",
    "windows_installer_acceptance",
    "gui_interaction_matrix",
    "long_path_content_verification"
)) {
    Write-Log "running $suite"
    $suiteOutput = & $python (Join-Path "tools\acceptance" "$suite.py") --output (Join-Path $out "$suite.json") 2>&1
    $suiteOutput | Out-File (Join-Path $out "$suite.log") -Encoding UTF8
    Write-Log "$suite finished with exit code $LASTEXITCODE"
}

# The high impact paths run inside the disposable sandbox, so a failed rollback
# cannot touch the host.
Write-Log "running the high impact governance verification inside the sandbox"
$env:CDM_CONFIRM = "HIGH-IMPACT-VERIFY"
$env:CDM_REPORT = Join-Path $out "high-impact-live-verification.json"
$impactOutput = powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo "tools\acceptance\g83_high_impact_live_verification.ps1") 2>&1
$impactOutput | Out-File (Join-Path $out "high-impact.log") -Encoding UTF8
Write-Log "high impact verification finished with exit code $LASTEXITCODE"

$state = [ordered]@{
    captured_at = (Get-Date).ToString("s")
    os = (Get-CimInstance Win32_OperatingSystem).Caption
    applied_dpi = (Get-ItemProperty "HKCU:\Control Panel\Desktop\WindowMetrics" -ErrorAction SilentlyContinue).AppliedDPI
    hibernation = (powercfg /a | Out-String)
    pagefile = (Get-CimInstance Win32_PageFileUsage | Select-Object Name, AllocatedBaseSize | ConvertTo-Json -Compress)
    automatic_pagefile = (Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile
    restore_points = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue).Count
    shadow_storage = (vssadmin list shadowstorage | Out-String)
}
$state | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $out "state-after.json") -Encoding UTF8
Write-Log "sandbox acceptance finished; evidence is in the mapped host folder"
