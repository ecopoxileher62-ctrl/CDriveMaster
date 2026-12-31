<#
    Runs a Windows guest with QEMU and the firmware of EDK2.

    The firmware of a hypervisor is not always able to start a medium that
    the specification describes correctly.  The firmware of EDK2 is the
    reference implementation, and it starts what the specification says, so
    it is used here to tell the two apart: when a medium starts here but not
    there, the medium was never the problem.

    The machine starts from a disk that holds the general boot manager, the
    boot configuration and the setup environment, and the images come from
    the original medium that is attached as a disc.  The installation goes
    to a sparse image on the disk of the host.

    The screen of the machine is written to a file on request, because the
    screen of a virtual machine cannot be read from here otherwise.

    Parameters:
      BootDisk       the disk that the machine starts from
      IsoPath        the installation medium, attached as the source of the
                     images
      InstallImage   the image that receives the installation
      Minutes        how long the machine is watched
      QemuHome       the folder that holds the program and the firmware
      ScreenTarget   where the picture of the screen is written
#>
[CmdletBinding()]
param(
    [string]$BootDisk = "C:\cdmwork\windows10-bootdisk7.vhdx",
    [string]$IsoPath = "C:\cdmwork\win10.iso",
    [string]$InstallImage = "C:\cdmwork\qemu-install.img",
    [int]$Minutes = 20,
    [int]$InstallSizeGb = 40,
    [string]$QemuHome = "C:\qemu",
    [string]$ScreenTarget = "C:\cdmwork\screen.ppm"
)
$ErrorActionPreference = "Continue"

$program = Join-Path $QemuHome "qemu-system-x86_64.exe"
$firmware = Join-Path $QemuHome "share\edk2-x86_64-code.fd"
foreach ($needed in @($program, $firmware, $BootDisk)) {
    if (-not (Test-Path $needed)) {
        Write-Output ("something is missing at " + $needed)
        exit 2
    }
}

$work = "C:\cdmwork"
New-Item -ItemType Directory -Force $work | Out-Null
$variables = Join-Path $work "ovmf-vars.fd"
$serial = Join-Path $work "qemu-serial.log"
$errors = Join-Path $work "qemu-stderr.log"

# The firmware keeps its settings in a second image of its own, and it has to
# be writable and empty, so a blank one of the same size is used for it.
if (-not (Test-Path $variables) -or (Get-Item $variables).Length -ne (Get-Item $firmware).Length) {
    $blank = New-Object byte[] (Get-Item $firmware).Length
    [System.IO.File]::WriteAllBytes($variables, $blank)
}

# The image of the installation is a sparse file, so the size of a disk of
# forty gigabytes costs nothing until it is written to.
if (-not (Test-Path $InstallImage)) {
    New-Item -ItemType File -Path $InstallImage -Force | Out-Null
    & fsutil.exe sparse setflag $InstallImage | Out-Null
    & fsutil.exe file seteof $InstallImage ($InstallSizeGb * 1GB) | Out-Null
}

Remove-Item $serial -Force -ErrorAction SilentlyContinue
Remove-Item $errors -Force -ErrorAction SilentlyContinue

$arguments = @(
    "-machine", "q35",
    "-m", "4096",
    "-smp", "4",
    "-accel", "tcg,thread=multi",
    "-drive", "file=$firmware,if=pflash,format=raw,unit=0,readonly=on",
    "-drive", "file=$variables,if=pflash,format=raw,unit=1",
    "-drive", "file=$BootDisk,format=vhdx,if=none,id=bootdisk",
    "-device", "ide-hd,drive=bootdisk,bus=ide.0",
    "-drive", "file=$InstallImage,format=raw,if=none,id=disk0",
    "-device", "ide-hd,drive=disk0,bus=ide.1",
    "-vga", "std",
    "-boot", "c",
    "-display", "none",
    "-monitor", "tcp:127.0.0.1:4444,server,nowait",
    "-serial", "file:$serial",
    "-netdev", "user,id=n0,hostfwd=tcp:127.0.0.1:13389-:3389",
    "-device", "virtio-net-pci,netdev=n0"
)
if ($IsoPath) {
    $arguments += @("-drive", "file=$IsoPath,format=raw,if=none,id=cd0",
                    "-device", "ide-cd,drive=cd0,bus=ide.2")
}
if ($AnswerIsoPath -and (Test-Path $AnswerIsoPath)) {
    # The answer file travels on a medium of its own, because the setup
    # environment reads it from the root of a removable medium, and the disk
    # that carries the boot programs is not one of them.
    $arguments += @("-drive", "file=$AnswerIsoPath,format=raw,if=none,id=cd1",
                    "-device", "ide-cd,drive=cd1,bus=ide.3")
}

Write-Output "starting the machine"
$process = Start-Process -FilePath $program -ArgumentList $arguments -PassThru `
    -RedirectStandardError $errors
Write-Output ("the machine runs as " + $process.Id)

for ($minute = 1; $minute -le $Minutes; $minute++) {
    Start-Sleep -Seconds 60
    if ($process.HasExited) {
        Write-Output ("the machine stopped with code " + $process.ExitCode)
        break
    }
    Write-Output ("[" + $minute + "] the machine is running")
}

Write-Output "----- what the program reported -----"
if (Test-Path $errors) { Get-Content $errors -Tail 15 } else { Write-Output "(nothing)" }
Write-Output "----- end -----"
