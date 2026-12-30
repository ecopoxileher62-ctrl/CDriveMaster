<#
    Captures what the firmware of a machine prints.

    A machine that fails to start shows the reason on its screen, and the
    screen of a virtual machine is not readable from here.  The firmware can
    be told to write its console to the serial port of the machine instead,
    and that port can be read while the machine runs.

    The captured text is written to a file, so that the reason survives the
    machine being switched off.

    Parameters:
      VmName        the name of the virtual machine
      BootVhdPath   the disk that the machine starts from
      IsoPath       the medium that the images come from
      InstallVhdPath the disk that the installation is meant for
      PipeName      the name of the pipe that the port is connected to
      WatchMinutes  how long the machine is watched
#>
[CmdletBinding()]
param(
    [string]$VmName = "CDM-UefiProbe",
    [string]$BootVhdPath = "",
    [string]$IsoPath = "",
    [string]$InstallVhdPath = "",
    [string]$PipeName = "cdm-uefi-log",
    [int]$WatchMinutes = 6
)
$ErrorActionPreference = "Continue"

$work = "C:\cdmwork"
New-Item -ItemType Directory -Force $work | Out-Null
$capture = Join-Path $work "uefi-console.log"
if (Test-Path $capture) { Remove-Item $capture -Force -ErrorAction SilentlyContinue }

if (Get-VM -Name $VmName -ErrorAction SilentlyContinue) {
    Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
    Remove-VM -Name $VmName -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
}
Get-VHD -Path "C:\cdmwork\*.vhdx" -ErrorAction SilentlyContinue |
    ForEach-Object { Dismount-VHD -Path $_.Path -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2

Write-Output "creating the machine"
New-VM -Name $VmName -Generation 2 -MemoryStartupBytes (4096MB) -SwitchName "Default Switch" | Out-Null
Set-VMProcessor -VMName $VmName -Count 4

if ($InstallVhdPath) {
    Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
        -ControllerLocation 0 -Path $InstallVhdPath | Out-Null
}
if ($BootVhdPath) {
    Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
        -ControllerLocation 2 -Path $BootVhdPath | Out-Null
    $bootDrive = Get-VMHardDiskDrive -VMName $VmName |
        Where-Object { $_.Path -eq $BootVhdPath } | Select-Object -First 1
    if ($bootDrive) {
        Set-VMFirmware -VMName $VmName -FirstBootDevice $bootDrive -ErrorAction SilentlyContinue
    }
}
if ($IsoPath) {
    Add-VMDvdDrive -VMName $VmName -ControllerNumber 0 -ControllerLocation 3 -Path $IsoPath | Out-Null
}

# The console of the firmware goes to the serial port, and the port is
# connected to a pipe that is read while the machine runs.
try {
    Set-VMFirmware -VMName $VmName -ConsoleMode COM1 -ErrorAction Stop
    Write-Output "the console of the firmware goes to the serial port"
} catch {
    Write-Output ("the console could not be moved: " + $_.Exception.Message)
}
try {
    Set-VMComPort -VMName $VmName -Number 1 -Path "\\.\pipe\$PipeName" -ErrorAction Stop
    Write-Output ("the serial port is connected to the pipe " + $PipeName)
} catch {
    Write-Output ("the serial port could not be connected: " + $_.Exception.Message)
}

$job = Start-Job -ScriptBlock {
    param($pipe, $path)
    $client = New-Object System.IO.Pipes.NamedPipeClientStream(".", $pipe, [System.IO.Pipes.PipeDirection]::In)
    try {
        $client.Connect(30000)
        $stream = New-Object System.IO.StreamReader($client, [System.Text.Encoding]::ASCII)
        $writer = New-Object System.IO.StreamWriter($path, $false, [System.Text.Encoding]::UTF8)
        while (($line = $stream.ReadLine()) -ne $null) {
            $writer.WriteLine($line)
            $writer.Flush()
        }
    } catch {
        Add-Content -Path $path -Value ("(the pipe ended: " + $_.Exception.Message + ")")
    }
} -ArgumentList $PipeName, $capture

Start-VM -Name $VmName | Out-Null
Write-Output "the machine is running"

$deadline = (Get-Date).AddMinutes($WatchMinutes)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 15
    $state = (Get-VM -Name $VmName).State.ToString()
    Write-Output ("state=" + $state)
}

Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Stop-Job $job -ErrorAction SilentlyContinue
Remove-Job $job -Force -ErrorAction SilentlyContinue

Write-Output "----- the console of the firmware -----"
if (Test-Path $capture) {
    Get-Content $capture
} else {
    Write-Output "(nothing was captured)"
}
Write-Output "----- end -----"
exit 0
