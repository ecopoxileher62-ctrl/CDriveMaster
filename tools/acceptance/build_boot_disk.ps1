<#
    Builds the disk that the firmware starts the machine from.

    The loader of the Windows installation medium is built for a disc: it
    reads the medium as a disc and finds nothing on a block device, so a
    machine cannot be started from a disk that holds only those files.

    The loader that a machine already uses to start its own Windows is a
    different one.  It is the general boot manager, it reads the boot
    configuration of the medium from any volume, and it is signed by the
    same vendor, so a firmware with secure boot enabled accepts it.

    This script therefore writes a disk that holds that boot manager, the
    boot configuration of the installation medium and the setup environment
    that the configuration names.  The machine starts from this disk, and
    the images that are installed come from the medium that is attached.

    The layout of the disk is:

      one partition   the firmware partition, holds the boot manager, the
                      boot configuration, the setup environment and the
                      answer file
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$BootTarget = "C:\cdmwork\windows10-bootdisk.vhdx",
    [string]$BootManagerPath = "C:\Windows\Boot\EFI\bootmgfw.efi",
    [string]$AnswerFile = "C:\cdmwork\autounattend.xml",
    [string]$BcdPath = "",
    [string]$BootImagePath = "",
    [int]$EspSizeGb = 3
)

$ErrorActionPreference = "Continue"

if (-not (Test-Path $IsoPath)) {
    Write-Output "the installation media is missing"
    exit 2
}
if (-not (Test-Path $BootManagerPath)) {
    Write-Output "the boot manager of this machine is missing at $BootManagerPath"
    exit 2
}

$work = "C:\cdmwork"
$mountPoint = Join-Path $work "esp-boot"
New-Item -ItemType Directory -Force $work | Out-Null

if (Test-Path $BootTarget) {
    Dismount-VHD -Path $BootTarget -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Remove-Item $BootTarget -Force -ErrorAction SilentlyContinue
}
Remove-Item $mountPoint -Force -Recurse -ErrorAction SilentlyContinue

Write-Output ("writing the boot disk " + $BootTarget)
New-VHD -Path $BootTarget -SizeBytes ($EspSizeGb * 1GB) -Dynamic | Out-Null
$disk = Mount-VHD -Path $BootTarget -Passthru | Get-Disk
Start-Sleep -Seconds 2
Initialize-Disk -Number $disk.Number -PartitionStyle GPT -ErrorAction Stop | Out-Null

$firmwareType = "{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}"
$partition = New-Partition -DiskNumber $disk.Number -UseMaximumSize `
    -GptType $firmwareType -ErrorAction Stop
Format-Volume -Partition $partition -FileSystem FAT32 `
    -NewFileSystemLabel "ESP" -Confirm:$false -Force | Out-Null
Write-Output ("boot disk " + $disk.Number + " partition " + $partition.PartitionNumber)

New-Item -ItemType Directory -Force $mountPoint | Out-Null
Add-PartitionAccessPath -DiskNumber $disk.Number `
    -PartitionNumber $partition.PartitionNumber -AccessPath $mountPoint | Out-Null

Write-Output "reading the installation medium"
$image = Mount-DiskImage -ImagePath $IsoPath -PassThru
Start-Sleep -Seconds 3
$volume = Get-Volume -DiskImage $image | Select-Object -First 1
$source = "$($volume.DriveLetter):\"
Write-Output ("medium is mounted at " + $source)

function Copy-Item-Or-Skip([string]$from, [string]$to) {
    if (-not (Test-Path $from)) {
        Write-Output ("  missing, skipped: " + $from)
        return
    }
    New-Item -ItemType Directory -Force (Split-Path -Parent $to) | Out-Null
    Copy-Item $from $to -Force
}

# The boot manager of this machine takes the place of the loader of the
# medium, because it reads the boot configuration from any volume.
Copy-Item-Or-Skip $BootManagerPath (Join-Path $mountPoint "EFI\BOOT\BOOTX64.EFI")

# The boot configuration of the medium names the setup environment and the
# description of it.  Both have to be on the same volume as the
# configuration, because the names are relative to it.
if ($BcdPath -and (Test-Path $BcdPath)) {
    # A configuration that waits for a choice on the screen holds a machine
    # that nobody is watching, so the wait is removed from the copy that is
    # used here.
    Copy-Item-Or-Skip $BcdPath (Join-Path $mountPoint "EFI\Microsoft\Boot\BCD")
} else {
    Copy-Item-Or-Skip (Join-Path $source "efi\Microsoft\Boot\BCD") `
        (Join-Path $mountPoint "EFI\Microsoft\Boot\BCD")
}
Copy-Item-Or-Skip (Join-Path $source "efi\Microsoft\Boot\winsipolicy.p7b") `
    (Join-Path $mountPoint "EFI\Microsoft\Boot\winsipolicy.p7b")
if ($BootImagePath -and (Test-Path $BootImagePath)) {
    # A copy of the setup environment that carries the answer file inside it
    # is used when one is given.  The setup environment reads the answer file
    # from its own folder before it looks at the media, so a copy that
    # carries it needs no second medium and no key presses.
    Copy-Item-Or-Skip $BootImagePath (Join-Path $mountPoint "sources\boot.wim")
} else {
    Copy-Item-Or-Skip (Join-Path $source "sources\boot.wim") `
        (Join-Path $mountPoint "sources\boot.wim")
}
Copy-Item-Or-Skip (Join-Path $source "boot\boot.sdi") `
    (Join-Path $mountPoint "boot\boot.sdi")
Copy-Item-Or-Skip (Join-Path $source "boot\boot.sdi") `
    (Join-Path $mountPoint "sources\boot.sdi")

if (Test-Path $AnswerFile) {
    Copy-Item-Or-Skip $AnswerFile (Join-Path $mountPoint "autounattend.xml")
}

Dismount-DiskImage -ImagePath $IsoPath | Out-Null
Remove-PartitionAccessPath -DiskNumber $disk.Number `
    -PartitionNumber $partition.PartitionNumber -AccessPath $mountPoint | Out-Null
Dismount-VHD -Path $BootTarget | Out-Null

# The firmware looks for the boot manager at a fixed path, so the result is
# checked before the disk is used for anything.
$check = Mount-VHD -Path $BootTarget -PassThru | Get-Disk
Start-Sleep -Seconds 2
$checkPartition = Get-Partition -DiskNumber $check.Number |
    Where-Object { $_.Type -eq "System" } | Select-Object -First 1
New-Item -ItemType Directory -Force $mountPoint | Out-Null
Add-PartitionAccessPath -DiskNumber $check.Number `
    -PartitionNumber $checkPartition.PartitionNumber -AccessPath $mountPoint | Out-Null
$loader = Join-Path $mountPoint "EFI\BOOT\BOOTX64.EFI"
if (-not (Test-Path $loader)) {
    Write-Output ("the boot manager is missing at " + $loader)
    exit 5
}
foreach ($name in @("EFI\Microsoft\Boot\BCD", "sources\boot.wim", "boot\boot.sdi")) {
    if (-not (Test-Path (Join-Path $mountPoint $name))) {
        Write-Output ("the boot disk is incomplete, " + $name + " is missing")
        exit 5
    }
}
Write-Output "the boot disk is complete"
Remove-PartitionAccessPath -DiskNumber $check.Number `
    -PartitionNumber $checkPartition.PartitionNumber -AccessPath $mountPoint | Out-Null
Dismount-VHD -Path $BootTarget | Out-Null

Write-Output ("the boot disk is ready: " + $BootTarget)
Write-Output ("size: " + [math]::Round((Get-Item $BootTarget).Length / 1MB, 1) + " MB")
exit 0
