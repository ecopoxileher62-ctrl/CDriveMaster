<#
    Runs inside the Windows Sandbox session.

    The sandbox is disposable: every change made here disappears when the
    sandbox is closed, which is exactly the reversible environment the high
    impact governance verification needs.  Results are written into the mapped
    host folder so the host can pick them up.

    Order matters.  The high impact governance verification is pure PowerShell
    and runs first, because that is the evidence the sandbox exists to produce
    and it must not depend on a package installation.  The Python based suites
    run afterwards and a failure there never invalidates the high impact
    result.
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
function Write-Json($value, [string]$name) {
    try {
        $value | ConvertTo-Json -Depth 8 | Set-Content -Path (Join-Path $out $name) -Encoding UTF8
    } catch {
        Write-Log ("failed to write " + $name + ": " + $_.Exception.Message)
    }
}

Write-Log "sandbox acceptance started"

# ---------------------------------------------------------------------------
# Step 1: state before any change (pure PowerShell, no dependencies)
# ---------------------------------------------------------------------------
function Get-SandboxState {
    return [ordered]@{
        captured_at = (Get-Date).ToString("s")
        os = (Get-CimInstance Win32_OperatingSystem).Caption
        os_build = (Get-CimInstance Win32_OperatingSystem).BuildNumber
        applied_dpi = (Get-ItemProperty "HKCU:\Control Panel\Desktop\WindowMetrics" -ErrorAction SilentlyContinue).AppliedDPI
        hibernation = (powercfg /a | Out-String)
        pagefile = @(Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue |
            Select-Object Name, AllocatedBaseSize, CurrentUsage | ConvertTo-Json -Compress)
        automatic_pagefile = (Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile
        restore_points = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue).Count
        shadow_storage = (vssadmin list shadowstorage 2>&1 | Out-String)
    }
}

$before = Get-SandboxState
Write-Json $before "state-before.json"
Write-Log "state before captured"

# ---------------------------------------------------------------------------
# Step 2: high impact governance verification (pure PowerShell)
# ---------------------------------------------------------------------------
Write-Log "running the high impact governance verification inside the sandbox"
$env:CDM_CONFIRM = "HIGH-IMPACT-VERIFY"
$env:CDM_REPORT = Join-Path $out "high-impact-live-verification.json"
# The sandbox is disposable, so the services the verification needs may be
# enabled here without touching the host.
$env:CDM_PREPARE_SERVICES = "1"
# The certificate is copied into the sandbox so the chain can be verified
# there, which is what a real certificate replaces.
$certificateFile = Join-Path $repo "release\0.10.5\signing-certificate.cer"
if (Test-Path $certificateFile) {
    $trustInstall = & certutil.exe -addstore -f Root $certificateFile 2>&1
    Write-Log ("certificate trust: " + ($trustInstall | Select-Object -Last 1))
}

$trustOutput = powershell.exe -NoProfile -ExecutionPolicy Bypass `
    -File (Join-Path $repo "tools\acceptance\verify_signing_trust.ps1") 2>&1
$trustOutput | Out-File (Join-Path $out "signing-trust.log") -Encoding UTF8
Write-Log "the signing trust verification finished"

$impactOutput = powershell.exe -NoProfile -ExecutionPolicy Bypass `
    -File (Join-Path $repo "tools\acceptance\g83_high_impact_live_verification.ps1") 2>&1
$impactOutput | Out-File (Join-Path $out "high-impact.log") -Encoding UTF8
$impactExit = $LASTEXITCODE
Write-Log "high impact verification finished with exit code $impactExit"

# ---------------------------------------------------------------------------
# Step 3: state after the changes and the rollback
# ---------------------------------------------------------------------------
$after = Get-SandboxState
Write-Json $after "state-after.json"
Write-Log "state after captured"

$summary = [ordered]@{
    captured_at = (Get-Date).ToString("s")
    os = $after.os
    os_build = $after.os_build
    high_impact_exit_code = $impactExit
    high_impact_report = "high-impact-live-verification.json"
    state_before = "state-before.json"
    state_after = "state-after.json"
    python_available = $false
    python_suites = @()
}
# The summary is the completion marker for the host, so it is only written
# once the whole run is over.
Write-Json $summary "high-impact-done.json"

# ---------------------------------------------------------------------------
# Step 4: Python based suites (optional, never blocks the high impact result)
# ---------------------------------------------------------------------------
function Get-PythonPath {
    # The host provides a ready to use Python through a mapped folder, which
    # avoids a slow installation inside the sandbox.
    foreach ($mapped in @('C:\py\python.exe', 'C:\py\Scripts\python.exe')) {
        if (Test-Path $mapped) { return $mapped }
    }
    $found = (Get-Command python -ErrorAction SilentlyContinue).Source
    if ($found) { return $found }
    foreach ($candidate in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files (x86)\Python312\python.exe"
    )) {
        if (Test-Path $candidate) { return $candidate }
    }
    $found = (Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Recurse -Filter python.exe `
        -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
    if ($found) { return $found }
    return $null
}

$pythonHasTk = $false
$python = Get-PythonPath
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
    if (Test-Path $installer) {
        try {
            # Every switch must be its own element: a single string would be
            # passed as one argument and the installer would open its
            # interactive wizard and wait forever inside the sandbox.
            # A TargetDir must not be used because a path with spaces would be
            # split into separate arguments.
            $installerArgs = @("/quiet", "InstallAllUsers=0", "PrependPath=0",
                "Include_test=0", "Include_launcher=0", "AssociateFiles=0",
                "Shortcuts=0", "Include_doc=0", "Include_dev=0")
            $proc = Start-Process -FilePath $installer -ArgumentList $installerArgs -PassThru
            if (-not $proc.WaitForExit(1500000)) {
                Write-Log "the installer did not finish within twenty five minutes; stopping it"
                try { $proc.Kill() } catch { }
            } else {
                Write-Log ("installer finished with exit code {0}" -f $proc.ExitCode)
            }
        } catch {
            Write-Log ("installer failed: " + $_.Exception.Message)
        }
    }
$python = Get-PythonPath
if ($python) {
    # A half finished installation leaves a python.exe that cannot find its
    # own standard library, so the interpreter is probed before it is used.
    $probe = Invoke-Captured $python @("-c", "import sys, tkinter; print(sys.version)")
    if ($probe.exit_code -ne 0) {
        Write-Log ("the installed python is not usable: " + $probe.output)
        $python = $null
    } else {
        Write-Log ("python verified: " + $probe.output)
        $pythonHasTk = $true
    }
}
}
if (-not $python) {
    Write-Log "python is not present; trying the portable embeddable distribution"
    $zipPath = Join-Path $env:TEMP "python-embed.zip"
    $embedDir = Join-Path $env:TEMP "python-embed"
    try {
        & curl.exe -L --fail --silent --show-error --max-time 900 `
            -o $zipPath "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
        if ((Test-Path $zipPath) -and ((Get-Item $zipPath).Length -gt 500000)) {
            Write-Log ("downloaded the embeddable distribution: {0} bytes" -f (Get-Item $zipPath).Length)
            Expand-Archive -Path $zipPath -DestinationPath $embedDir -Force
            $python = Join-Path $embedDir "python.exe"
            if (Test-Path $python) {
                $pth = Get-ChildItem $embedDir -Filter "python*._pth" -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($pth) {
                    $content = Get-Content $pth.FullName
                    $content = $content -replace "^#\s*import site", "import site"
                    Set-Content -Path $pth.FullName -Value $content -Encoding ASCII
                }
                Write-Log "embeddable python is ready"
                $probe = Invoke-Captured $python @("-c", "import sys; print(sys.version)")
                if ($probe.exit_code -ne 0) {
                    Write-Log ("the embeddable python is not usable: " + $probe.output)
                    $python = $null
                } else {
                    Write-Log ("embeddable python verified: " + $probe.output)
                    # The embeddable distribution has no tkinter, so the user
                    # interface suites cannot run with it.
                    $tk = Invoke-Captured $python @("-c", "import tkinter; print('tk ok')")
                    $pythonHasTk = ($tk.exit_code -eq 0)
                    Write-Log ("tkinter available in the embeddable python: " + $pythonHasTk)
                }
            }
        }
    } catch {
        Write-Log ("embeddable download failed: " + $_.Exception.Message)
    }
}

if (-not $python) {
    Write-Log "python is unavailable; the high impact evidence is complete and the Python suites are skipped"
    Write-Json $summary "summary.json"
    Write-Log "sandbox acceptance finished; evidence is in the mapped host folder"
    exit 0
}
Write-Log "python: $python"
$summary.python_available = $true
$summary.python_has_tkinter = [bool]($pythonHasTk)

$env:PYTHONPATH = Join-Path $repo "src"
# The evidence of the host machine must not be overwritten by a run inside
# the disposable session.
$env:CDM_L4_EVIDENCE_DIR = Join-Path $out "l4-evidence"
Set-Location $repo

$suiteResults = @()
foreach ($suite in @(
    "l4_live_acceptance",
    "windows_installer_acceptance",
    "gui_interaction_matrix",
    "long_path_content_verification",
    "dpi_real_scaling_acceptance",
    "notebook_clipping_check"
)) {
    Write-Log "running $suite"
    # Each suite runs as its own process with a hard time limit, so a suite
    # that blocks cannot stall the whole acceptance run.
    $suiteLog = Join-Path $out "$suite.log"
    $suiteJson = Join-Path $out "$suite.json"
    $proc = Start-Process -FilePath $python `
        -ArgumentList @((Join-Path "tools\acceptance" "$suite.py"), "--output", $suiteJson) `
        -WorkingDirectory $repo -NoNewWindow -PassThru `
        -RedirectStandardOutput $suiteLog -RedirectStandardError "$suiteLog.err"
    if (-not $proc.WaitForExit(900000)) {
        Write-Log "$suite did not finish within fifteen minutes; stopping it"
        try { $proc.Kill() } catch { }
        $suiteExit = 124
    } else {
        $suiteExit = $proc.ExitCode
    }
    Write-Log "$suite finished with exit code $suiteExit"
    $suiteResults += @{ name = $suite; exit_code = $suiteExit }
}

$summary.python_suites = $suiteResults
Write-Json $summary "summary.json"
Write-Log "sandbox acceptance finished; evidence is in the mapped host folder"
