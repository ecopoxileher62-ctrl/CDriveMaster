[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [string]$SignPfx = "",
    [string]$SignPassword = "",
    [string]$TimestampUrl = "http://timestamp.digicert.com"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $ProjectRoot

if (-not $IsWindows -and $env:OS -ne "Windows_NT") {
    throw "Windows packaging must run on Windows 10/11; cross-building from Linux/macOS is unsupported."
}
$Os = Get-CimInstance Win32_OperatingSystem
if ($Os.Caption -notmatch "Windows 10|Windows 11") {
    throw "Supported build hosts are Windows 10/11 only. Detected: $($Os.Caption)"
}
if ([Environment]::Is64BitOperatingSystem -ne $true) {
    throw "A 64-bit Windows build host is required."
}

$Python = Get-Command py -ErrorAction SilentlyContinue
if (-not $Python) { throw "Python Launcher 'py' not found. Install Python 3.11+ x64." }
$PythonExe = $null
foreach ($Minor in @("3.13","3.12","3.11")) {
    $PreviousEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $Probe = & py "-$Minor" -c "import sys,struct,tkinter; assert sys.version_info >= (3,11); assert struct.calcsize('P')*8 == 64; print(sys.executable)" 2>$null
        $ProbeExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $PreviousEap
    }
    if ($ProbeExit -eq 0 -and $Probe) {
        $PythonExe = ($Probe | Select-Object -Last 1).Trim()
        break
    }
}
if (-not $PythonExe) { throw "Python 3.11+ x64 is required, with working Tkinter. Checked py -3.13, -3.12, -3.11." }

$Version = (& $PythonExe -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])").Trim()
if (-not $Version) { throw "Unable to read project version from pyproject.toml." }

# The Windows version resource must agree with the project version, otherwise the
# shipped executables would advertise a different version than the installer.
foreach ($VersionFile in @("version_info.txt", "version_info_cleanupcenter.txt")) {
    $ResourcePath = Join-Path $ProjectRoot "packaging\windows\$VersionFile"
    if (-not (Test-Path $ResourcePath)) { throw "Missing Windows version resource: $ResourcePath" }
    $ResourceText = Get-Content -Raw $ResourcePath
    if ($ResourceText -notmatch "StringStruct\('FileVersion', '$Version'\)") {
        throw "Windows version resource $VersionFile does not declare FileVersion $Version. Update it before packaging."
    }
}

$Venv = Join-Path $ProjectRoot ".venv-build"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    & $PythonExe -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create build virtual environment." }
}
& $VenvPython -m pip install --disable-pip-version-check --upgrade "pip<26"
if ($LASTEXITCODE -ne 0) { throw "pip bootstrap failed." }
& $VenvPython -m pip install --disable-pip-version-check -e . "pyinstaller>=6.10,<7"
if ($LASTEXITCODE -ne 0) { throw "Project/PyInstaller installation failed." }

# Check runtime environment before packaging; this is a diagnostic, not a claim of full feature acceptance.
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
& $VenvPython -m cdrivemaster --self-check --root C:\ --output (Join-Path $ProjectRoot "build-self-check.json")
if ($LASTEXITCODE -ne 0) { throw "Runtime self-check failed; build stopped." }

if (-not $SkipTests) {
    & $VenvPython -m unittest discover -s tests -t . -v
    if ($LASTEXITCODE -ne 0) { throw "Automated test suite failed; build stopped." }
}

$Dist = Join-Path $ProjectRoot "dist"
$Build = Join-Path $ProjectRoot "build"
if (Test-Path $Dist) { Remove-Item $Dist -Recurse -Force }
if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }

& $VenvPython -m PyInstaller --noconfirm --clean packaging/windows/CDriveMaster.spec
if ($LASTEXITCODE -ne 0) { throw "Main application packaging failed." }
& $VenvPython -m PyInstaller --noconfirm --clean packaging/windows/CDriveMaster-CleanupCenter.spec
if ($LASTEXITCODE -ne 0) { throw "Cleanup center packaging failed." }

$MainExe = Join-Path $Dist "CDriveMaster\CDriveMaster.exe"
$CleanupExe = Join-Path $Dist "CDriveMaster-CleanupCenter\CDriveMaster-CleanupCenter.exe"
if (-not (Test-Path $MainExe)) { throw "Main EXE missing: $MainExe" }
if (-not (Test-Path $CleanupExe)) { throw "Cleanup center EXE missing: $CleanupExe" }
if ((Get-Item $MainExe).Length -lt 1MB) { throw "Main EXE is unexpectedly small; packaging may be incomplete." }
if ((Get-Item $CleanupExe).Length -lt 1MB) { throw "Cleanup center EXE is unexpectedly small; packaging may be incomplete." }

# Optional Authenticode signing. Nothing is signed unless a certificate is supplied,
# and a signature that does not verify is treated as a build failure.
if ($SignPfx) {
    $SignTool = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if (-not $SignTool) {
        $SdkTool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin" -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($SdkTool) { $SignTool = [pscustomobject]@{ Source = $SdkTool.FullName } }
    }
    if (-not $SignTool) {
        throw "signtool.exe was not found. Install the Windows SDK or build without -SignPfx."
    }
    if (-not (Test-Path $SignPfx)) { throw "Signing certificate not found: $SignPfx" }
}

function Invoke-ReleaseSignature {
    param([Parameter(Mandatory=$true)][string]$Target)
    if (-not $SignPfx) { return }
    & $SignTool.Source sign /f $SignPfx /p $SignPassword /fd SHA256 /tr $TimestampUrl /td SHA256 $Target
    if ($LASTEXITCODE -ne 0) { throw "signtool failed for $Target" }
    $Signature = Get-AuthenticodeSignature -FilePath $Target
    if ($Signature.Status -ne "Valid") {
        throw "Authenticode signature for $Target is not valid (status: $($Signature.Status))."
    }
    if (-not $Signature.TimeStamperCertificate) {
        throw "Signature for $Target has no timestamp certificate."
    }
    Write-Host "Signed $Target (status: $($Signature.Status), timestamped)"
}

# Sign the payloads before any copy, compression or installer compilation.
Invoke-ReleaseSignature -Target $MainExe
Invoke-ReleaseSignature -Target $CleanupExe

$Release = Join-Path $Dist "CDriveMaster-Portable"
New-Item -ItemType Directory -Path $Release -Force | Out-Null
Copy-Item (Join-Path $Dist "CDriveMaster\*") $Release -Recurse -Force
Copy-Item (Join-Path $ProjectRoot "*.bat") $Release
Copy-Item "README.md" $Release
Copy-Item "docs\ROADMAP.md" $Release
Copy-Item "docs\G8.0.5_RELEASE_NOTES.md" $Release
Copy-Item "dist\CDriveMaster-CleanupCenter\*" (Join-Path $Release "CleanupCenter") -Recurse -Force

$Zip = Join-Path $Dist "CDriveMaster-$Version-Windows-x64-Portable.zip"
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path (Join-Path $Release "*") -DestinationPath $Zip -CompressionLevel Optimal
if (-not (Test-Path $Zip)) { throw "Portable archive was not created." }

$HashFile = "$Zip.sha256"
$Hash = (Get-FileHash -Algorithm SHA256 $Zip).Hash.ToLowerInvariant()
"$Hash  $(Split-Path -Leaf $Zip)" | Set-Content -Encoding ascii $HashFile

if (-not $SkipInstaller) {
    $ISCC = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if (-not $ISCC) {
        $ISCC = Get-Command iscc.exe -ErrorAction SilentlyContinue
    }
    if (-not $ISCC) {
        throw "Inno Setup compiler (ISCC.exe) is required for the installer. Install Inno Setup, or explicitly pass -SkipInstaller to build portable ZIP only."
    }
    & $ISCC.Source "/DAppVersion=$Version" "packaging\windows\CDriveMaster.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup installer compilation failed." }
    $Installer = Join-Path $Dist "CDriveMaster-$Version-Windows-x64-Setup.exe"
    if (-not (Test-Path $Installer)) { throw "Installer EXE missing: $Installer" }
    # Hash the final installer bytes, after optional signing.
    Invoke-ReleaseSignature -Target $Installer
    $InstallerHash = (Get-FileHash -Algorithm SHA256 $Installer).Hash.ToLowerInvariant()
    "$InstallerHash  $(Split-Path -Leaf $Installer)" | Set-Content -Encoding ascii "$Installer.sha256"
}


Write-Host "Portable release created: $Zip"
Write-Host "SHA-256: $Hash"
if (-not $SkipInstaller) { Write-Host "Installer created: $Installer" }
Write-Warning "Build completion is not Windows runtime acceptance. Complete docs\G8.0.5_WINDOWS_ACCEPTANCE.md on clean Windows 10/11 machines before public release."
