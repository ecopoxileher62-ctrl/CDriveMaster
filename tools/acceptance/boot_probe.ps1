<#
    A short test that shows whether an installation medium can boot at all.

    The full harness waits for the guest operating system, which takes far
    longer than it takes to find out that the media never boots.  This script
    creates the machine, starts it and then watches two things: the heartbeat
    of the integration services, which reports that the setup environment is
    running, and the size of the target disk, which grows once the
    installation writes to it.

    Parameters:
      IsoPath         the installation medium, attached as the source of the
                      images
      BootIsoPath     a medium that the firmware can boot, which holds the
                      setup environment
      BootVhdPath     a disk that the firmware can boot, which holds the boot
                      manager and the setup environment
      InstallVhdPath  the disk that the installation is meant for
      VmName          the name of the virtual machine
      Generation      1 or 2
      WatchMinutes    how long the machine is watched
#>
[CmdletBinding()]
param(
    [string]$IsoPath = "",
    [string]$BootIsoPath = "",
    [string]$BootVhdPath = "",
    [string]$InstallVhdPath = "",
    [string]$VmName = "CDM-BootProbe",
    [ValidateSet(1, 2)][int]$Generation = 2,
    [switch]$DisableSecureBoot,
    [int]$WatchMinutes = 10
)
$ErrorActionPreference = "Continue"

function Invoke-GuestCommand([string]$machine, [int]$TimeoutSeconds = 30) {
    # The command channel of the guest does not answer with an error when the
    # guest is not there yet, it simply waits.  The wait is therefore bound,
    # so that a machine that never starts does not hold the run for hours.
    $job = Start-Job -ScriptBlock {
        param($name)
        try {
            Invoke-Command -VMName $name -ScriptBlock { $env:COMPUTERNAME } -ErrorAction Stop
        } catch {
            ""
        }
    } -ArgumentList $machine
    try {
        if (Wait-Job $job -Timeout $TimeoutSeconds) {
            $answer = Receive-Job $job
            if ($answer) { return @($answer)[0] }
        }
    } finally {
        Stop-Job $job -ErrorAction SilentlyContinue
        Remove-Job $job -Force -ErrorAction SilentlyContinue
    }
    return ""
}

$work = "C:\cdmwork"
New-Item -ItemType Directory -Force $work | Out-Null

if (Get-VM -Name $VmName -ErrorAction SilentlyContinue) {
    Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
    Remove-VM -Name $VmName -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
}

Write-Output ("creating generation " + $Generation)
if ($Generation -eq 1) {
    New-VM -Name $VmName -Generation 1 -MemoryStartupBytes (4096MB) -SwitchName "Default Switch" | Out-Null
} else {
    New-VM -Name $VmName -Generation 2 -MemoryStartupBytes (4096MB) -SwitchName "Default Switch" | Out-Null
}
Set-VMProcessor -VMName $VmName -Count 4
if ($Generation -eq 2 -and $DisableSecureBoot) {
    Set-VMFirmware -VMName $VmName -EnableSecureBoot Off -ErrorAction SilentlyContinue
    Write-Output "secure boot is off"
}

# The target disk takes the first slot so that it is the first disk the
# setup environment sees.
if ($InstallVhdPath) {
    Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
        -ControllerLocation 0 -Path $InstallVhdPath -ErrorAction Stop | Out-Null
    Write-Output ("target disk attached: " + $InstallVhdPath)
}
if ($BootIsoPath) {
    $bootDvd = Add-VMDvdDrive -VMName $VmName -ControllerNumber 0 -ControllerLocation 2 `
        -Path $BootIsoPath -Passthru
    Write-Output ("boot medium attached: " + $BootIsoPath)
}
if ($BootVhdPath) {
    Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
        -ControllerLocation 2 -Path $BootVhdPath -ErrorAction Stop | Out-Null
    Write-Output ("boot disk attached: " + $BootVhdPath)
}
if ($IsoPath) {
    Add-VMDvdDrive -VMName $VmName -ControllerNumber 0 -ControllerLocation 3 -Path $IsoPath | Out-Null
    Write-Output ("the source medium is attached: " + $IsoPath)
}

if ($Generation -eq 2) {
    if ($BootIsoPath) {
        Set-VMFirmware -VMName $VmName -FirstBootDevice $bootDvd -ErrorAction SilentlyContinue
    }
    if ($BootVhdPath) {
        $bootDrive = Get-VMHardDiskDrive -VMName $VmName |
            Where-Object { $_.Path -eq $BootVhdPath } | Select-Object -First 1
        if ($bootDrive) {
            Set-VMFirmware -VMName $VmName -FirstBootDevice $bootDrive -ErrorAction SilentlyContinue
        }
    }
    $names = @((Get-VMFirmware -VMName $VmName).BootOrder | ForEach-Object { $_.Device })
    Write-Output ("boot order: " + ($names -join " | "))
}

Start-VM -Name $VmName | Out-Null
Write-Output "the machine is running"

$previous = 0
$beat = $false
for ($i = 1; $i -le ($WatchMinutes * 2); $i++) {
    Start-Sleep -Seconds 30
    $state = (Get-VM -Name $VmName).State.ToString()
    $heartbeat = (Get-VMIntegrationService -VMName $VmName -Name "Heartbeat" -ErrorAction SilentlyContinue).PrimaryStatusDescription
    $size = 0
    if ($InstallVhdPath -and (Test-Path $InstallVhdPath)) {
        $size = (Get-Item $InstallVhdPath).Length
    }
    $delta = if ($previous -eq 0) { 0 } else { [math]::Round(($size - $previous) / 1MB, 1) }
    # The heartbeat of the integration services is not a sure sign, because
    # the setup environment does not always report it.  The command channel
    # is the sure one: it answers as soon as the environment runs.
    $answer = Invoke-GuestCommand -machine $VmName -TimeoutSeconds 20
    Write-Output ("[{0}] state={1} heartbeat={2} channel={3} target disk={4} MB (+{5} MB)" -f `
        $i, $state, $heartbeat, $answer, [math]::Round($size / 1MB, 1), $delta)
    $previous = $size
    if ($answer) {
        Write-Output ("the setup environment answers as " + $answer)
        $beat = $true
        break
    }
    if ($heartbeat -eq "OK") {
        Write-Output "the integration services report a running guest"
        $beat = $true
        break
    }
}

if ($beat) {
    Write-Output "the medium boots"
} else {
    Write-Output "the media did not boot"
}
