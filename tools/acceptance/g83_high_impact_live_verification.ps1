<#
    G8.3.3 live verification for the high-impact Windows governance paths.

    Run this ONLY inside a disposable virtual machine that has a snapshot you
    can restore.  The script records the state before every change, applies the
    change through the same commands the product uses, verifies the result and
    then rolls the change back, verifying the rollback as well.

    Environment variables (set by the caller so no non-ASCII literal is needed):
      CDM_CONFIRM   must equal HIGH-IMPACT-VERIFY
      CDM_REPORT    optional path of the JSON report to write
#>
$ErrorActionPreference = "Continue"
$confirm = $env:CDM_CONFIRM
if ($confirm -ne "HIGH-IMPACT-VERIFY") {
    Write-Host "Refusing to run: set CDM_CONFIRM=HIGH-IMPACT-VERIFY inside a snapshot protected test machine."
    exit 2
}
$reportPath = if ($env:CDM_REPORT) { $env:CDM_REPORT } else { "high-impact-live-verification.json" }
$results = [ordered]@{ generated_at = (Get-Date).ToString("s"); steps = [ordered]@{} }

function Save-Report {
    $results | ConvertTo-Json -Depth 8 | Set-Content -Path $reportPath -Encoding UTF8
}

function Get-HibernationState {
    $output = (& powercfg.exe /a 2>&1 | Out-String)
    $enabled = -not ($output -match "Hibernate is not available" -or $output -match "hibernate is not available")
    return [ordered]@{
        hiberfil_exists = (Test-Path "C:\hiberfil.sys")
        hiberfil_size = if (Test-Path "C:\hiberfil.sys") { (Get-Item "C:\hiberfil.sys" -Force).Length } else { 0 }
        hibernate_supported = $enabled
        raw = $output.Trim()
    }
}

function Get-PagefileState {
    $usage = Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue |
        Select-Object Name, AllocatedBaseSize, CurrentUsage
    $auto = (Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile
    return [ordered]@{
        automatic_managed = [bool]$auto
        pagefiles = @($usage)
    }
}

function Get-RestorePointState {
    $points = Get-ComputerRestorePoint -ErrorAction SilentlyContinue |
        Sort-Object SequenceNumber -Descending |
        Select-Object -First 5 SequenceNumber, Description, CreationTime
    return [ordered]@{ count = @($points).Count; newest = @($points)[0] }
}

function Get-ShadowStorageState {
    $raw = (& vssadmin.exe list shadowstorage 2>&1 | Out-String)
    $used = 0L; $maximum = 0L
    foreach ($line in ($raw -split "`r?`n")) {
        if ($line -match "Used Shadow Copy Storage space|已用卷影副本存储空间") {
            if ($line -match "([0-9.]+)\s*(bytes|字节)") { $used = [long]([double]$Matches[1]) }
        }
        if ($line -match "Maximum Shadow Copy Storage space|最大卷影副本存储空间") {
            if ($line -match "([0-9.]+)\s*(GB|MB|TB)") {
                $factor = if ($Matches[2] -eq "GB") { 1GB } elseif ($Matches[2] -eq "TB") { 1TB } else { 1MB }
                $maximum = [long]([double]$Matches[1] * $factor)
            }
        }
    }
    return [ordered]@{ used_bytes = $used; maximum_bytes = $maximum; raw = $raw.Trim() }
}

function Get-RecoveryPartitions {
    return @(Get-Partition -ErrorAction SilentlyContinue |
        Where-Object { $_.Type -match "Recovery|Reserved" } |
        Select-Object DiskNumber, PartitionNumber, DriveLetter, Type, Size)
}

# 1) hibernation: off -> verify -> on -> verify
$before = Get-HibernationState
& powercfg.exe /hibernate off 2>&1 | Out-Null
$afterOff = Get-HibernationState
& powercfg.exe /hibernate on 2>&1 | Out-Null
$afterRollback = Get-HibernationState
$results.steps["hibernation"] = [ordered]@{
    before = $before
    after_change = $afterOff
    after_rollback = $afterRollback
    verified_removed = ($before.hiberfil_exists -and -not $afterOff.hiberfil_exists)
    verified_restored = ($afterRollback.hiberfil_exists -eq $before.hiberfil_exists)
}

# 2) pagefile: record -> switch to a custom file on D: -> record -> restore system managed
$pageBefore = Get-PagefileState
$pageAfter = $null
$pageRollback = $null
if ($pageBefore.automatic_managed) {
    & wmic.exe computersystem set AutomaticManagedPagefile=False 2>&1 | Out-Null
    $pageAfter = Get-PagefileState
    & wmic.exe computersystem set AutomaticManagedPagefile=True 2>&1 | Out-Null
    $pageRollback = Get-PagefileState
}
$results.steps["pagefile"] = [ordered]@{
    before = $pageBefore
    after_change = $pageAfter
    after_rollback = $pageRollback
    requires_reboot = $true
    note = "WMI page file changes only take effect after a reboot; verify with evaluate_pagefile_migration_state."
}

# 3) restore points: create one and verify it appears (never delete)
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

# 4) shadow copy quota: raise -> verify -> restore the previous maximum
$shadowBefore = Get-ShadowStorageState
$shadowAfter = $null
$shadowRollback = $null
if ($shadowBefore.maximum_bytes -gt 0) {
    $target = [math]::Min($shadowBefore.maximum_bytes * 2, 32GB)
    & vssadmin.exe resize shadowstorage /for=D: /on=D: /maxsize=$([long]($target / 1MB)) 2>&1 | Out-Null
    $shadowAfter = Get-ShadowStorageState
    & vssadmin.exe resize shadowstorage /for=D: /on=D: /maxsize=$([long]($shadowBefore.maximum_bytes / 1MB)) 2>&1 | Out-Null
    $shadowRollback = Get-ShadowStorageState
}
$results.steps["shadow_storage"] = [ordered]@{
    before = $shadowBefore
    after_change = $shadowAfter
    after_rollback = $shadowRollback
    note = "Microsoft warns that resizing shadow storage can delete existing shadow copies irreversibly."
}

# 5) recovery partitions: read only, the product must never touch them
$results.steps["recovery_partitions"] = [ordered]@{
    partitions = @(Get-RecoveryPartitions)
    protected_by_product = $true
    note = "The product only reports these partitions; it offers no delete or resize operation for them."
}

Save-Report
Write-Host "HIGH-IMPACT VERIFICATION DONE -> $reportPath"
