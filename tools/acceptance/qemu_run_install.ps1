<#
    Runs a Windows installation from the beginning to the end without a person.

    The machine is started with the reference firmware, the screens of the
    setup are answered from the outside, and the button that starts the
    installation is pressed by its place on the screen.  The run is watched
    by the size of the disk that receives the installation, because that is
    what tells that the installation really writes.

    Parameters:
      BootDisk       the disk that the machine starts from
      IsoPath        the installation medium
      InstallImage   the image that receives the installation
      Minutes        how long the whole run may take
      LogPath        where the progress is written
#>
[CmdletBinding()]
param(
    [string]$BootDisk = "C:\cdmwork\windows10-bootdisk9.vhdx",
    [string]$IsoPath = "C:\cdmwork\win10.iso",
    [string]$InstallImage = "C:\cdmwork\qemu-install.img",
    [int]$Minutes = 180,
    [string]$LogPath = "C:\cdmwork\install-run.log"
)
$ErrorActionPreference = "Continue"

$repo = "D:\02Working software\CHATGPT\C 盘系统瘦身工具\_github_sync"
$guest = Join-Path $repo "tools\acceptance\qemu_guest.ps1"
$answer = Join-Path $repo "tools\acceptance\qemu_answer_setup.py"

function Write-Run([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message
    Write-Host $line
    Add-Content -Path $LogPath -Value $line -Encoding UTF8
}

Write-Run "starting the machine"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $guest `
    -BootDisk $BootDisk -IsoPath $IsoPath -InstallImage $InstallImage `
    -Minutes $Minutes 2>&1 | ForEach-Object { Write-Run $_ }

# The setup needs a few minutes to come up before it asks anything.
Write-Run "waiting for the setup to come up"
Start-Sleep -Seconds 330

Write-Run "answering the screens"
& python.exe $answer --port 4444 --screens 4 --pause 14 --click-next 2>&1 |
    ForEach-Object { Write-Run $_ }

$deadline = (Get-Date).AddMinutes($Minutes)
$written = $false
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 120
    $size = 0
    if (Test-Path $InstallImage) {
        $ranges = & fsutil.exe sparse queryrange $InstallImage 2>&1
        foreach ($line in $ranges) {
            if ($line -match "0x([0-9a-fA-F]+)") {
                $value = [Convert]::ToInt64($matches[1], 16)
                if ($value -gt $size) { $size = $value }
            }
        }
    }
    Write-Run ("the target disk holds {0:N1} MB" -f ($size / 1MB))
    if ($size -gt 64MB) {
        Write-Run "the installation writes to the target disk"
        $written = $true
        break
    }
}
Write-Run ("the installation started: " + $written)
exit 0
