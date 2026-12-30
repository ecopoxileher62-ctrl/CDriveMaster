<#
    G8.3.3 live verification for the high-impact Windows governance paths.

    Run this ONLY inside a disposable virtual machine that has a snapshot you
    can restore.  The script records the state before every change, applies the
    change through the same commands the product uses, verifies the result and
    then rolls the change back, verifying the rollback as well.

    Environment variables (set by the caller so no non-ASCII literal is needed):
      CDM_CONFIRM   must equal HIGH-IMPACT-VERIFY
      CDM_REPORT    optional path of the JSON report to write
      CDM_PREPARE_SERVICES
                    when set to 1 the script may enable and start the Windows
                    services the verification needs (VSS and System Restore).
                    Only use this inside a disposable environment.
#>
$ErrorActionPreference = "Continue"
$confirm = $env:CDM_CONFIRM
if ($confirm -ne "HIGH-IMPACT-VERIFY") {
    Write-Host "Refusing to run: set CDM_CONFIRM=HIGH-IMPACT-VERIFY inside a snapshot protected test machine."
    exit 2
}
$prepareServices = ($env:CDM_PREPARE_SERVICES -eq "1")
$reportPath = if ($env:CDM_REPORT) { $env:CDM_REPORT } else { "high-impact-live-verification.json" }
$results = [ordered]@{ generated_at = (Get-Date).ToString("s"); steps = [ordered]@{} }

function Save-Report {
    $results | ConvertTo-Json -Depth 8 | Set-Content -Path $reportPath -Encoding UTF8
}

function Invoke-Captured([string]$file, [string[]]$arguments) {
    $output = (& $file @arguments 2>&1 | Out-String).Trim()
    return [ordered]@{ exit_code = $LASTEXITCODE; output = $output }
}

function Invoke-CimScript([string]$body) {
    # Run a CIM snippet in a child PowerShell so a terminating CIM error cannot
    # take the verification script down with it.
    return Invoke-Captured "powershell.exe" @("-NoProfile", "-NonInteractive", "-Command", $body)
}

function Get-HibernationState {
    $output = (& powercfg.exe /a 2>&1 | Out-String)
    $text = $output.ToLowerInvariant()
    # The firmware line is what decides whether hiberfil.sys can exist at all.
    # Both the English and the Chinese wording must be recognised.
    $unavailable = @(
        "hibernate is not available",
        "hibernate is unavailable",
        "the system firmware does not support hibernation",
        "系统固件不支持休眠",
        "休眠不可用"
    )
    $supported = $true
    foreach ($needle in $unavailable) {
        if ($text.Contains($needle)) { $supported = $false }
    }
    $hiberfil = Test-Path "C:\hiberfil.sys"
    return [ordered]@{
        hiberfil_exists = $hiberfil
        hiberfil_size = if ($hiberfil) { (Get-Item "C:\hiberfil.sys" -Force).Length } else { 0 }
        hibernate_supported = $supported
        raw = $output.Trim()
    }
}

function Get-PagefileState {
    $usage = Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue |
        Select-Object Name, AllocatedBaseSize, CurrentUsage
    $settings = Get-CimInstance Win32_PageFileSetting -ErrorAction SilentlyContinue |
        Select-Object Name, InitialSize, MaximumSize
    $auto = (Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile
    return [ordered]@{
        automatic_managed = [bool]$auto
        pagefiles = @($usage)
        settings = @($settings)
    }
}

function Get-RestorePointState {
    $points = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue |
        Sort-Object SequenceNumber -Descending |
        Select-Object -First 5 SequenceNumber, Description, CreationTime)
    $service = Get-Service -Name "swprv" -ErrorAction SilentlyContinue
    return [ordered]@{
        count = $points.Count
        newest = $points[0]
        restore_service_status = if ($service) { [string]$service.Status } else { "MISSING" }
        restore_service_start_type = if ($service) { [string]$service.StartType } else { "MISSING" }
    }
}

function Get-ShadowStorageState {
    $raw = (& vssadmin.exe list shadowstorage 2>&1 | Out-String)
    $used = 0L; $maximum = 0L
    $volumes = @()
    $current = $null
    foreach ($line in ($raw -split "`r?`n")) {
        if ($line -match "(?:For\s+)?(?:Volume|卷):\s*\(([A-Za-z]:)\)") { $current = $Matches[1] }
        if ($line -match "Used Shadow Copy Storage space|已用卷影副本存储空间") {
            if ($line -match "([0-9.]+)\s*(bytes|字节)") { $used = [long]([double]$Matches[1]) }
        }
        if ($line -match "Maximum Shadow Copy Storage space|最大卷影副本存储空间") {
            if ($line -match "([0-9.]+)\s*(GB|MB|TB)") {
                $factor = if ($Matches[2] -eq "GB") { 1GB } elseif ($Matches[2] -eq "TB") { 1TB } else { 1MB }
                $maximum = [long]([double]$Matches[1] * $factor)
            }
        }
        if ($current -and $line -match "(?:on|卷影副本存储卷|Shadow Copy Storage volume)\s*:?\s*\(([A-Za-z]:)\)") {
            $volumes += [ordered]@{ volume = $current; on = $Matches[1] }
            $current = $null
        }
    }
    return [ordered]@{
        used_bytes = $used
        maximum_bytes = $maximum
        volumes = $volumes
        raw = $raw.Trim()
    }
}

function Get-RecoveryPartitions {
    return @(Get-Partition -ErrorAction SilentlyContinue |
        Where-Object { $_.Type -match "Recovery|Reserved" } |
        Select-Object DiskNumber, PartitionNumber, DriveLetter, Type, Size)
}

function Get-ServiceState([string]$name) {
    $service = Get-Service -Name $name -ErrorAction SilentlyContinue
    if (-not $service) {
        return [ordered]@{ present = $false; status = "MISSING"; start_type = "MISSING" }
    }
    return [ordered]@{
        present = $true
        status = [string]$service.Status
        start_type = [string]$service.StartType
    }
}

# ---------------------------------------------------------------------------
# 0) service preparation (only inside a disposable environment)
# ---------------------------------------------------------------------------
$servicePrep = [ordered]@{
    requested = $prepareServices
    vss_before = Get-ServiceState "VSS"
    swprv_before = Get-ServiceState "swprv"
    actions = @()
}
if ($prepareServices) {
    foreach ($name in @("VSS", "swprv")) {
        $service = Get-Service -Name $name -ErrorAction SilentlyContinue
        if (-not $service) {
            $servicePrep.actions += @{ service = $name; result = "not installed" }
            continue
        }
        try {
            if ($service.StartType -eq "Disabled") {
                Set-Service -Name $name -StartupType Manual -ErrorAction Stop
                $servicePrep.actions += @{ service = $name; result = "start type changed to Manual" }
            } else {
                $servicePrep.actions += @{ service = $name; result = "start type already $($service.StartType)" }
            }
        } catch {
            $servicePrep.actions += @{ service = $name; result = "start type change failed: $($_.Exception.Message)" }
        }
        try {
            if ($service.Status -ne "Running") {
                Start-Service -Name $name -ErrorAction Stop
                $servicePrep.actions += @{ service = $name; result = "started" }
            } else {
                $servicePrep.actions += @{ service = $name; result = "already running" }
            }
        } catch {
            $servicePrep.actions += @{ service = $name; result = "start failed: $($_.Exception.Message)" }
        }
    }
    try {
        Enable-ComputerRestore -Drive "C:\" -ErrorAction Stop
        $servicePrep.actions += @{ service = "SystemRestore"; result = "enabled on C:" }
    } catch {
        $servicePrep.actions += @{ service = "SystemRestore"; result = "enable failed: $($_.Exception.Message)" }
    }
}
$servicePrep.vss_after = Get-ServiceState "VSS"
$servicePrep.swprv_after = Get-ServiceState "swprv"
$results.steps["service_preparation"] = $servicePrep

# ---------------------------------------------------------------------------
# 1) hibernation: off -> verify -> on -> verify
# ---------------------------------------------------------------------------
$before = Get-HibernationState
$hiberOffOutput = Invoke-Captured "powercfg.exe" @("/hibernate", "off")
$afterOff = Get-HibernationState
$hiberOnOutput = Invoke-Captured "powercfg.exe" @("/hibernate", "on")
$afterRollback = Get-HibernationState
$results.steps["hibernation"] = [ordered]@{
    before = $before
    after_change = $afterOff
    after_rollback = $afterRollback
    disable_output = $hiberOffOutput
    enable_output = $hiberOnOutput
    verified_removed = if ($before.hibernate_supported) {
        ($before.hiberfil_exists -and -not $afterOff.hiberfil_exists)
    } else { "not applicable: the firmware does not support hibernation" }
    verified_restored = ($afterRollback.hiberfil_exists -eq $before.hiberfil_exists)
    note = "The sandbox firmware may not implement hibernation at all; that is reported instead of being counted as a pass."
}

# ---------------------------------------------------------------------------
# 2) pagefile: system managed -> custom file -> back to system managed
# ---------------------------------------------------------------------------
$pageBefore = Get-PagefileState
$pageAfter = $null
$pageRollback = $null
$pageActions = @()
if ($pageBefore.automatic_managed) {
    # The commands are exactly the ones the product runs, including the
    # Set-CimInstance -InputObject form and the uint32 casts that Win32_ and
    # the CIM type checker require.
    $disable = Invoke-CimScript (
        "`$cs = Get-CimInstance Win32_ComputerSystem; " +
        "Set-CimInstance -InputObject `$cs -Property @{AutomaticManagedPagefile=`$false} -ErrorAction Stop | Out-Null; " +
        "'automatic management disabled'"
    )
    $pageActions += @{ step = "disable automatic management"; result = $disable }
    $pageAfter = Get-PagefileState

    $custom = Invoke-CimScript (
        "Get-CimInstance Win32_PageFileSetting -ErrorAction SilentlyContinue | Remove-CimInstance -ErrorAction SilentlyContinue; " +
        "New-CimInstance -ClassName Win32_PageFileSetting -Namespace root/cimv2 -Property @{ " +
        "Name='C:\pagefile.sys'; InitialSize=[uint32]2048; MaximumSize=[uint32]4096 } -ErrorAction Stop | Out-Null; " +
        "'custom page file created'"
    )
    $pageActions += @{ step = "create an explicit page file"; result = $custom }
    $pageWithCustom = Get-PagefileState

    $restore = Invoke-CimScript (
        "Get-CimInstance Win32_PageFileSetting -ErrorAction SilentlyContinue | Remove-CimInstance -ErrorAction SilentlyContinue; " +
        "`$cs = Get-CimInstance Win32_ComputerSystem; " +
        "Set-CimInstance -InputObject `$cs -Property @{AutomaticManagedPagefile=`$true} -ErrorAction Stop | Out-Null; " +
        "'system management restored'"
    )
    $pageActions += @{ step = "restore system management"; result = $restore }
    $pageRollback = Get-PagefileState
    $pageAfter = [ordered]@{
        automatic_managed = $pageAfter.automatic_managed
        pagefiles = $pageAfter.pagefiles
        settings = $pageWithCustom.settings
    }
}
$results.steps["pagefile"] = [ordered]@{
    before = $pageBefore
    after_change = $pageAfter
    after_rollback = $pageRollback
    actions = $pageActions
    requires_reboot = $true
    verified_switched_off = if ($pageAfter) { (-not $pageAfter.automatic_managed) } else { "not applicable" }
    verified_explicit_configuration = if ($pageAfter) {
        (@($pageAfter.settings).Count -gt 0)
    } else { "not applicable" }
    verified_restored = if ($pageRollback) { $pageRollback.automatic_managed } else { "not applicable" }
    note = "The page file size itself is applied by Windows at the next boot, so the configuration change is what this step verifies."
}

# ---------------------------------------------------------------------------
# 3) restore points: create one and verify it appears (never delete)
# ---------------------------------------------------------------------------
$restoreBefore = Get-RestorePointState
$checkpointScript = "Checkpoint-Computer -Description 'C Drive Master G8.3.3 verification' -RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop; 'created'"
$createOutput = (& powershell.exe -NoProfile -NonInteractive -Command $checkpointScript 2>&1 | Out-String).Trim()
$restoreAfter = Get-RestorePointState
$results.steps["restore_points"] = [ordered]@{
    before = $restoreBefore
    after_change = $restoreAfter
    create_output = $createOutput
    verified_created = ($restoreAfter.count -gt $restoreBefore.count)
    note = "Restore points are never deleted by the product; cleanup happens in the Windows System Protection dialog."
}

# ---------------------------------------------------------------------------
# 4) shadow copy quota: create -> raise -> verify -> restore -> remove
# ---------------------------------------------------------------------------
$shadowBefore = Get-ShadowStorageState
$shadowAfter = $null
$shadowRollback = $null
$shadowActions = @()
$shadowTarget = $null
if ($shadowBefore.volumes.Count -gt 0) {
    $shadowTarget = $shadowBefore.volumes[0].volume
}
if (-not $shadowTarget -and $prepareServices) {
    # vssadmin has no create command.  Enabling System Protection creates the
    # association, so the state is re-read instead of forcing one.
    Write-Log "re-reading the shadow storage state after the service preparation"
    $shadowBefore = Get-ShadowStorageState
    if ($shadowBefore.volumes.Count -gt 0) { $shadowTarget = $shadowBefore.volumes[0].volume }
}
if ($shadowTarget -and $shadowBefore.maximum_bytes -gt 0) {
    $target = [math]::Min($shadowBefore.maximum_bytes * 2, 32GB)
    # The size must carry a unit: a bare number is read as a byte count and
    # vssadmin rejects it with "Specified number is invalid".
    $targetMb = [long]($target / 1MB)
    $restoreMb = [long]($shadowBefore.maximum_bytes / 1MB)
    $raise = Invoke-Captured "vssadmin.exe" @("resize", "shadowstorage", "/for=$shadowTarget", "/on=$shadowTarget", "/maxsize=$($targetMb)MB")
    $shadowActions += @{ step = "raise the quota"; result = $raise }
    $shadowAfter = Get-ShadowStorageState
    $restore = Invoke-Captured "vssadmin.exe" @("resize", "shadowstorage", "/for=$shadowTarget", "/on=$shadowTarget", "/maxsize=$($restoreMb)MB")
    $shadowActions += @{ step = "restore the previous quota"; result = $restore }
    $shadowRollback = Get-ShadowStorageState
} else {
    $shadowActions += @{
        step = "skip the quota change"
        result = "no shadow storage association exists on this volume; vssadmin has no create or delete command for one"
    }
}
$results.steps["shadow_storage"] = [ordered]@{
    before = $shadowBefore
    after_change = $shadowAfter
    after_rollback = $shadowRollback
    actions = $shadowActions
    # The commands must have succeeded and the re-read value must show the
    # change; a failed command that leaves the quota untouched is not a pass.
    verified_raised = if ($shadowAfter) {
        ($raise.exit_code -eq 0) -and ($shadowAfter.maximum_bytes -gt $shadowBefore.maximum_bytes)
    } else { "not applicable" }
    verified_restored = if ($shadowRollback) {
        ($restore.exit_code -eq 0) -and ($shadowRollback.maximum_bytes -eq $shadowBefore.maximum_bytes)
    } else { "not applicable" }
    command_succeeded = if ($shadowAfter) { ($raise.exit_code -eq 0) } else { "not applicable" }
    rollback_command_succeeded = if ($shadowRollback) { ($restore.exit_code -eq 0) } else { "not applicable" }
    note = "Microsoft warns that resizing shadow storage can delete existing shadow copies irreversibly."
}
# ---------------------------------------------------------------------------
# 5) recovery partitions: read only, the product must never touch them
# ---------------------------------------------------------------------------
$results.steps["recovery_partitions"] = [ordered]@{
    partitions = @(Get-RecoveryPartitions)
    protected_by_product = $true
    note = "The product only reports these partitions; it offers no delete or resize operation for them."
}

Save-Report
Write-Host "HIGH-IMPACT VERIFICATION DONE -> $reportPath"
