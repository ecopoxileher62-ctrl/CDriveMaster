<#
    Builds the virtual disks that a Windows installation needs.

    Some installation media carry the EFI programs but no boot record that a
    firmware can use, so the machine finds nothing to start.  Such a medium
    still works when it is not asked to boot: the files on it are complete.

    This script writes those files into a virtual disk of their own and
    leaves a second virtual disk empty as the target of the installation.
    Keeping the two apart removes every guess about which partition the
    installation belongs on, because the target disk holds exactly one.

    The layout of the boot disk is:

      one partition   the firmware partition, holds the EFI programs and the
                      setup environment image

    The layout of the target disk is:

      one partition   the target of the installation, left empty on purpose

    Parameters:
      IsoPath        the installation media
      BootTarget     the virtual disk that the machine starts from
      InstallTarget  the virtual disk that the installation goes to
      VhdSizeGb      the size of the target disk
      EspSizeGb      the size of the firmware partition
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$BootTarget = "C:\cdmwork\windows10-boot.vhdx",
    [string]$InstallTarget = "C:\cdmwork\windows10-install.vhdx",
    [int]$VhdSizeGb = 40,
    [int]$EspSizeGb = 2
)

$ErrorActionPreference = "Continue"

if (-not (Test-Path $IsoPath)) {
    Write-Output "the installation media is missing"
    exit 2
}
if (-not (Get-Command Get-VHD -ErrorAction SilentlyContinue)) {
    Write-Output "the Hyper-V module is not available"
    exit 2
}

$work = "C:\cdmwork"
$mountPoint = Join-Path $work "esp-system"
New-Item -ItemType Directory -Force $work | Out-Null

function Remove-Disk([string]$path) {
    if (-not (Test-Path $path)) { return }
    Dismount-VHD -Path $path -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Remove-Item $path -Force -ErrorAction SilentlyContinue
}

Remove-Disk $BootTarget
Remove-Disk $InstallTarget
Remove-Item $mountPoint -Force -Recurse -ErrorAction SilentlyContinue

# ---------------------------------------------------------------------------
# The boot disk
# ---------------------------------------------------------------------------
Write-Output ("writing the boot disk " + $BootTarget)
New-VHD -Path $BootTarget -SizeBytes ($EspSizeGb * 2GB) -Dynamic | Out-Null
$bootDisk = Mount-VHD -Path $BootTarget -PassThru | Get-Disk
Start-Sleep -Seconds 2
Initialize-Disk -Number $bootDisk.Number -PartitionStyle GPT -ErrorAction Stop | Out-Null
$firmwareType = "{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}"
$firmwarePartition = New-Partition -DiskNumber $bootDisk.Number -UseMaximumSize `
    -GptType $firmwareType -ErrorAction Stop
Format-Volume -Partition $firmwarePartition -FileSystem FAT32 `
    -NewFileSystemLabel "ESP" -Confirm:$false -Force | Out-Null
Write-Output ("boot disk " + $bootDisk.Number + " partition " +
    $firmwarePartition.PartitionNumber + " (" + $firmwarePartition.Type + ")")

# The path has to exist before it can be used as a mount point.
New-Item -ItemType Directory -Force $mountPoint | Out-Null
Add-PartitionAccessPath -DiskNumber $bootDisk.Number `
    -PartitionNumber $firmwarePartition.PartitionNumber -AccessPath $mountPoint | Out-Null

Write-Output "reading the installation medium"
$image = Mount-DiskImage -ImagePath $IsoPath -PassThru
Start-Sleep -Seconds 3
$volume = Get-Volume -DiskImage $image | Select-Object -First 1
$source = "$($volume.DriveLetter):\"
Write-Output ("medium is mounted at " + $source)

function Copy-Tree([string]$from, [string]$to) {
    if (-not (Test-Path $from)) {
        Write-Output ("  missing, skipped: " + $from)
        return
    }
    New-Item -ItemType Directory -Force $to | Out-Null
    # The contents are copied, not the folder itself.  Copying the folder
    # would add a second level, and the firmware looks for the loader at
    # the fixed path EFI\BOOT\BOOTX64.EFI.
    Copy-Item -Path (Join-Path $from "*") -Destination $to -Recurse -Force -ErrorAction SilentlyContinue
}

# The firmware programs and the setup environment are the parts that have to
# be reachable from the firmware partition.
Write-Output "copying the firmware programs"
Copy-Tree (Join-Path $source "efi") (Join-Path $mountPoint "efi")

Write-Output "copying the setup environment"
New-Item -ItemType Directory -Force (Join-Path $mountPoint "sources") | Out-Null
New-Item -ItemType Directory -Force (Join-Path $mountPoint "boot") | Out-Null
$bootImage = Join-Path $source "sources\boot.wim"
Copy-Item $bootImage (Join-Path $mountPoint "sources\boot.wim") -Force
Copy-Item (Join-Path $source "boot\boot.sdi") (Join-Path $mountPoint "boot\boot.sdi") -Force
Write-Output ("  the setup environment is " +
    [math]::Round((Get-Item (Join-Path $mountPoint "sources\boot.wim")).Length / 1MB, 1) + " MB")

# The firmware looks for the loader at a fixed path, so the result is checked
# before the disk is used for anything.
$loader = Join-Path $mountPoint "EFI\BOOT\BOOTX64.EFI"
if (-not (Test-Path $loader)) {
    Write-Output ("the loader is missing at " + $loader)
    Dismount-DiskImage -ImagePath $IsoPath | Out-Null
    Remove-PartitionAccessPath -DiskNumber $bootDisk.Number `
        -PartitionNumber $firmwarePartition.PartitionNumber -AccessPath $mountPoint | Out-Null
    Dismount-VHD -Path $BootTarget | Out-Null
    exit 5
}
Write-Output ("  the loader is at " + $loader)

Dismount-DiskImage -ImagePath $IsoPath | Out-Null
Remove-PartitionAccessPath -DiskNumber $bootDisk.Number `
    -PartitionNumber $firmwarePartition.PartitionNumber -AccessPath $mountPoint | Out-Null
Dismount-VHD -Path $BootTarget | Out-Null

# ---------------------------------------------------------------------------
# The target disk
# ---------------------------------------------------------------------------
Write-Output ("writing the target disk " + $InstallTarget)
New-VHD -Path $InstallTarget -SizeBytes ($VhdSizeGb * 1GB) -Dynamic | Out-Null
$installDisk = Mount-VHD -Path $InstallTarget -PassThru | Get-Disk
Start-Sleep -Seconds 2
Initialize-Disk -Number $installDisk.Number -PartitionStyle GPT -ErrorAction Stop | Out-Null
# The reserved partition that a GPT disk carries would take the first number
# and leave the answer file with two possible targets.  It is not needed
# here, so it is removed and the target partition keeps the first number.
Get-Partition -DiskNumber $installDisk.Number | Where-Object { $_.Type -eq "Reserved" } |
    Remove-Partition -Confirm:$false -ErrorAction SilentlyContinue
$dataType = "{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}"
$dataPartition = New-Partition -DiskNumber $installDisk.Number -UseMaximumSize `
    -GptType $dataType -ErrorAction Stop
Format-Volume -Partition $dataPartition -FileSystem NTFS `
    -NewFileSystemLabel "WIN10" -Confirm:$false -Force | Out-Null
Write-Output ("target disk " + $installDisk.Number + " partition " +
    $dataPartition.PartitionNumber + " (" + $dataPartition.Type + ")")
Dismount-VHD -Path $InstallTarget | Out-Null

Write-Output "the virtual disks are ready"
Write-Output ("  boot disk:   " + $BootTarget + " (" +
    [math]::Round((Get-Item $BootTarget).Length / 1MB, 1) + " MB)")
Write-Output ("  target disk: " + $InstallTarget + " (" +
    [math]::Round((Get-Item $InstallTarget).Length / 1MB, 1) + " MB)")
exit 0
