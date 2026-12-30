<#
    G8.2 L4 acceptance: standard (non-administrator) account with a Chinese user
    name.  The script installs the release package, seeds user data, performs an
    overwrite upgrade, uninstalls and verifies that user data survives.

    Environment variables (set by the caller, so no non-ASCII literal is needed
    inside this file):
      CDM_REPO    - repository root (contains packaging\windows\CDriveMaster.iss)
      CDM_SETUP   - path to CDriveMaster-<version>-Windows-x64-Setup.exe
      CDM_ISCC    - path to ISCC.exe (Inno Setup compiler)

    The script creates a temporary local account, so it needs administrator
    rights and must be run on a test machine.
#>
$ErrorActionPreference = "Continue"
$repo = $env:CDM_REPO
$setup = $env:CDM_SETUP
$iscc = $env:CDM_ISCC
$shared = "C:\Users\Public\CDM-L4-LOG"
$pkgDir = "C:\Users\Public\CDM-L4-PKG"
# Chinese account name built from code points so file encoding cannot corrupt it.
$user = "CDM" + [char]0x6D4B + [char]0x8BD5 + [char]0x7528 + [char]0x6237
$password = "Cdm#Test2026!Ab"
$secure = ConvertTo-SecureString $password -AsPlainText -Force
$credential = New-Object System.Management.Automation.PSCredential($user, $secure)
$results = [ordered]@{
    "account" = $user
    "generated_at" = (Get-Date).ToString("s")
}

function Save-Results {
    $results | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $shared "standard-user-results.json") -Encoding UTF8
}

function Invoke-Probe([string]$scriptText, [string]$outputName) {
    $probeFile = Join-Path $shared "probe-$outputName.ps1"
    Set-Content -Path $probeFile -Value $scriptText -Encoding UTF8
    $outFile = Join-Path $shared "probe-$outputName.json"
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
        "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", $probeFile
    ) -Credential $credential -Wait -RedirectStandardOutput $outFile
    $raw = Get-Content $outFile -Raw -ErrorAction SilentlyContinue
    if ([string]::IsNullOrWhiteSpace($raw)) { return $null }
    try { return $raw | ConvertFrom-Json } catch { return $null }
}

$probeBody = @'
$ErrorActionPreference = "SilentlyContinue"
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{D9E5A4D7-7D4D-4B7A-93E7-1B6C0F0A9201}_is1"
$props = Get-ItemProperty $key
$appDir = if ($props) { $props.InstallLocation.TrimEnd("\") } else { "" }
$dataDir = Join-Path $env:USERPROFILE ".cdrivemaster"
$hashes = @{}
if ($dataDir) {
    Get-ChildItem -Path $dataDir -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
        $hashes[$_.FullName] = (Get-FileHash -Algorithm SHA256 $_.FullName).Hash
    }
}
$extra = if ($appDir) { Join-Path $appDir "user-data-keep.txt" } else { "" }
if ($extra -and (Test-Path $extra)) { $hashes[$extra] = (Get-FileHash -Algorithm SHA256 $extra).Hash }
[ordered]@{
    version = $props.DisplayVersion
    app_dir = $appDir
    registry_present = [bool]$props
    main_exe = [bool]($appDir -and (Test-Path (Join-Path $appDir "CDriveMaster.exe")))
    cleanup_exe = [bool]($appDir -and (Test-Path (Join-Path $appDir "CleanupCenter\CDriveMaster-CleanupCenter.exe")))
    uninstaller = [bool]($appDir -and (Test-Path (Join-Path $appDir "unins000.exe")))
    start_menu = @(Get-ChildItem -Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Filter "C Drive Master*" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
    hashes = $hashes
} | ConvertTo-Json -Compress
'@

$seedScript = @'
$ErrorActionPreference = "SilentlyContinue"
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{D9E5A4D7-7D4D-4B7A-93E7-1B6C0F0A9201}_is1"
$appDir = (Get-ItemProperty $key).InstallLocation.TrimEnd("\")
$dataDir = Join-Path $env:USERPROFILE ".cdrivemaster"
New-Item -ItemType Directory -Force (Join-Path $dataDir "system-change-journal") | Out-Null
Set-Content -Path (Join-Path $dataDir "space-history.json") -Value '{"records":["before-upgrade"]}' -Encoding UTF8
Set-Content -Path (Join-Path $dataDir "system-change-journal\record.json") -Value '{"record_id":"keep-me"}' -Encoding UTF8
Set-Content -Path (Join-Path $appDir "user-data-keep.txt") -Value "user file inside install dir" -Encoding UTF8
"seeded"
'@

# 1) test account and package staging
New-Item -ItemType Directory -Force $shared | Out-Null
New-Item -ItemType Directory -Force $pkgDir | Out-Null
try { Remove-LocalUser -Name $user -ErrorAction SilentlyContinue } catch { }
try {
    New-LocalUser -Name $user -Password $secure -PasswordNeverExpires -AccountNeverExpires `
        -Description "C Drive Master L4 acceptance test account" -ErrorAction Stop | Out-Null
    $results["account_created"] = $true
} catch {
    $results["account_created"] = $false
    $results["account_error"] = $_.Exception.Message
    Save-Results
    exit 2
}
Copy-Item $setup (Join-Path $pkgDir "CDriveMaster-Setup.exe") -Force
& icacls.exe $shared /grant "${user}:(OI)(CI)M" /T /Q 2>&1 | Out-Null

# 2) install as the standard user
$install = Start-Process -FilePath (Join-Path $pkgDir "CDriveMaster-Setup.exe") -ArgumentList @(
    "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", "/LOG=$shared\install.log"
) -Credential $credential -Wait -PassThru
$results["install_exit"] = $install.ExitCode
$installed = Invoke-Probe $probeBody "installed"
$results["installed_version"] = $installed.version
$results["installed_app_dir"] = $installed.app_dir
$results["installed_main_exe"] = $installed.main_exe
$results["installed_cleanup_exe"] = $installed.cleanup_exe
$results["installed_start_menu"] = $installed.start_menu

# 3) GUI start-up under the Chinese profile
$guiExe = if ($installed.app_dir) { Join-Path $installed.app_dir "CDriveMaster.exe" } else { "" }
if ($guiExe -and (Test-Path $guiExe)) {
    $proc = Start-Process -FilePath $guiExe -Credential $credential -PassThru
    Start-Sleep -Seconds 6
    $results["gui_alive_after_6s"] = (-not $proc.HasExited)
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
} else {
    $results["gui_alive_after_6s"] = $false
}

# 4) seed user data and record hashes
Invoke-Probe $seedScript "seed" | Out-Null
$before = Invoke-Probe $probeBody "before"
$results["user_data_hashes_before"] = $before.hashes

# 5) overwrite upgrade to 0.10.6 as the standard user
$upgradeDir = Join-Path $pkgDir "upgrade"
New-Item -ItemType Directory -Force $upgradeDir | Out-Null
$upgradeSetup = Join-Path $upgradeDir "CDriveMaster-0.10.6-Windows-x64-Setup.exe"
if (-not (Test-Path $upgradeSetup)) {
    & $iscc "/Q" "/O$upgradeDir" "/DAppVersion=0.10.6" (Join-Path $repo "packaging\windows\CDriveMaster.iss") | Out-Null
}
$upgrade = Start-Process -FilePath $upgradeSetup -ArgumentList @(
    "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", "/LOG=$shared\upgrade.log"
) -Credential $credential -Wait -PassThru
$results["upgrade_exit"] = $upgrade.ExitCode
$after = Invoke-Probe $probeBody "after"
$results["after_upgrade_version"] = $after.version
$results["after_upgrade_main_exe"] = $after.main_exe
$results["after_upgrade_cleanup_exe"] = $after.cleanup_exe
$results["after_upgrade_start_menu"] = $after.start_menu
$results["user_data_unchanged_after_upgrade"] = (
    ($before.hashes | ConvertTo-Json -Compress) -eq ($after.hashes | ConvertTo-Json -Compress)
)

# 6) uninstall as the standard user
$uninstaller = if ($after.app_dir) { Join-Path $after.app_dir "unins000.exe" } else { "" }
$results["uninstaller_present"] = [bool]($uninstaller -and (Test-Path $uninstaller))
if ($results["uninstaller_present"]) {
    $u = Start-Process -FilePath $uninstaller -ArgumentList @(
        "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=$shared\uninstall.log"
    ) -Credential $credential -Wait -PassThru
    $results["uninstall_exit"] = $u.ExitCode
    Start-Sleep -Seconds 5
}
$finalScript = $probeBody.Replace(
    '$appDir = if ($props) { $props.InstallLocation.TrimEnd("\") } else { "" }',
    '$appDir = "' + (($after.app_dir) -replace '"', '\"') + '"'
)
$final = Invoke-Probe $finalScript "final"
$results["registry_after_uninstall"] = $final.registry_present
$results["main_exe_after_uninstall"] = $final.main_exe
$results["cleanup_exe_after_uninstall"] = $final.cleanup_exe
$results["start_menu_after_uninstall"] = $final.start_menu
$results["user_data_unchanged_after_uninstall"] = (
    ($before.hashes | ConvertTo-Json -Compress) -eq ($final.hashes | ConvertTo-Json -Compress)
)
Save-Results
Write-Host "STANDARD USER ACCEPTANCE DONE"
