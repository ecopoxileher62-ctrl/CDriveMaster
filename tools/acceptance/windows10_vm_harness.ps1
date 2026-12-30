<#
    Builds a Hyper-V guest from a Windows installation medium and runs the
    acceptance suites inside it.

    The guest is disposable: a checkpoint is taken before any high impact
    change, and the machine can be thrown away afterwards, so nothing can
    affect the host.

    The machine starts from a boot disk that carries the firmware programs
    and the setup environment, and the images come from the attached medium.
    The installation goes to a second disk that holds exactly one partition,
    so the answer file never has to guess which partition it belongs on.

    Parameters:
      IsoPath        the Windows installation media, attached as the source
      BootVhdPath    the disk that carries the firmware programs
      InstallVhdPath the disk that the installation is meant for
      VmName         the name of the virtual machine
      Generation     1 for the legacy firmware, 2 for the UEFI firmware
      VhdSizeGb      size of the disk that holds the data for the page file
                     test
      DataDiskGb     size of the second disk, used for the cross disk page
                     file test
      GuestMemoryMb  memory of the guest
      TimeoutMinutes how long the unattended installation may take
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$BootVhdPath = "",
    [string]$InstallVhdPath = "",
    [string]$VmName = "CDM-Win10-Acceptance",
    [ValidateSet(1, 2)][int]$Generation = 2,
    [int]$VhdSizeGb = 64,
    [int]$DataDiskGb = 8,
    [int]$GuestMemoryMb = 4096,
    [int]$TimeoutMinutes = 90,
    [switch]$Remove,
    [string]$Repo = ""
)

$ErrorActionPreference = "Continue"

if (-not $Repo) {
    # tools\acceptance -> tools -> repository root
    $Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$Repo = (Resolve-Path $Repo).Path
$work = "C:\cdmwork"
$log = Join-Path $work "vm-harness.log"
$lockPath = Join-Path $work "harness.lock"

function Write-Log([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message
    Write-Host $line
    if (Test-Path $work) { Add-Content -Path $log -Value $line -Encoding UTF8 }
}

New-Item -ItemType Directory -Force $work | Out-Null

# ---------------------------------------------------------------------------
# Only one harness may work on the machine at a time.  Two runs against the
# same guest name fight over the same virtual disk, which produced nothing
# but broken evidence in earlier attempts.
# ---------------------------------------------------------------------------
$lock = $null
try {
    $lock = [System.IO.File]::Open($lockPath, "OpenOrCreate", "ReadWrite", "None")
} catch {
    Write-Log "another harness is already running for this machine"
    exit 9
}

try {
    if ($Remove) {
        if (Get-VM -Name $VmName -ErrorAction SilentlyContinue) {
            Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
            Remove-VM -Name $VmName -Force -ErrorAction SilentlyContinue
            Write-Log "removed the virtual machine"
        }
        Get-ChildItem $work -Filter "*.vhd*" -ErrorAction SilentlyContinue |
            Remove-Item -Force -ErrorAction SilentlyContinue
        exit 0
    }

    Write-Log ("ISO: " + $IsoPath + " exists=" + (Test-Path $IsoPath))
    if (-not (Test-Path $IsoPath)) {
        Write-Log "the installation media is missing"
        exit 2
    }
    if (-not (Get-Command Get-VM -ErrorAction SilentlyContinue)) {
        Write-Log "the Hyper-V module is not available"
        exit 2
    }

    if (Get-VM -Name $VmName -ErrorAction SilentlyContinue) {
        Write-Log "removing the previous virtual machine"
        Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
        Remove-VM -Name $VmName -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 5
    }

    # -----------------------------------------------------------------------
    # The answer file
    # -----------------------------------------------------------------------
    # The setup only reads a file called autounattend.xml from the root of the
    # medium it starts from, so the answer file carries that name.  The disk
    # that holds the target of the installation already has one partition, so
    # the answer file names that one.  The evaluation image carries its own
    # product key, so no key is written.
    $unattend = @"
<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <SetupUILanguage><UILanguage>en-US</UILanguage></SetupUILanguage>
      <InputLocale>0409:00000409</InputLocale>
      <SystemLocale>0409:00000409</SystemLocale>
      <UILanguage>0409:00000409</UILanguage>
      <UserLocale>0409:00000409</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskPartition wcm:action="add"><Type>Primary</Type><Extend>true</Extend></DiskPartition>
        </Disk>
        <WillShowUI>OnError</WillShowUI>
      </DiskConfiguration>
      <UserData>
        <AcceptEula>true</AcceptEula>
      </UserData>
      <ImageInstall><OSImage><InstallTo><DiskID>0</DiskID><PartitionID>1</PartitionID></InstallTo></OSImage></ImageInstall>
    </component>
  </settings>
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <ComputerName>CDMGUEST</ComputerName>
      <TimeZone>UTC</TimeZone>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <OOBE>
        <HideEULAPage>true</HideEULAPage>
        <HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
        <NetworkLocation>Work</NetworkLocation>
        <ProtectYourPC>3</ProtectYourPC>
        <SkipMachineOOBE>true</SkipMachineOOBE>
        <SkipUserOOBE>true</SkipUserOOBE>
      </OOBE>
      <UserAccounts>
        <AdministratorPassword>
          <Value></Value>
          <PlainText>true</PlainText>
        </AdministratorPassword>
      </UserAccounts>
    </component>
  </settings>
</unattend>
"@
    $unattendPath = Join-Path $work "autounattend.xml"
    Set-Content -Path $unattendPath -Value $unattend.TrimStart() -Encoding UTF8
    Write-Log ("answer file written to " + $unattendPath)

    # The answer file has to be on the medium before the machine starts,
    # because the setup reads it while it is still in its own environment.
    $answerIso = ""
    if ($BootVhdPath -and (Test-Path $BootVhdPath)) {
        Write-Log "putting the answer file on the boot disk"
        $bootDisk = Mount-VHD -Path $BootVhdPath -PassThru | Get-Disk
        Start-Sleep -Seconds 2
        $firmware = Get-Partition -DiskNumber $bootDisk.Number |
            Where-Object { $_.Type -eq "System" } | Select-Object -First 1
        if ($firmware) {
            $mountPoint = Join-Path $work "esp-answer"
            New-Item -ItemType Directory -Force $mountPoint | Out-Null
            Add-PartitionAccessPath -DiskNumber $bootDisk.Number `
                -PartitionNumber $firmware.PartitionNumber -AccessPath $mountPoint | Out-Null
            Copy-Item $unattendPath (Join-Path $mountPoint "autounattend.xml") -Force
            Remove-PartitionAccessPath -DiskNumber $bootDisk.Number `
                -PartitionNumber $firmware.PartitionNumber -AccessPath $mountPoint | Out-Null
            Write-Log "the answer file is on the boot disk"
        } else {
            Write-Log "the boot disk has no firmware partition"
        }
        Dismount-VHD -Path $BootVhdPath | Out-Null
    } else {
        # Without a boot disk the answer file travels on a medium of its own.
        # The Windows SDK tool that builds such an image is not installed, so
        # the image is written with the python builder of the repository.
        $answerIso = Join-Path $work "unattend.iso"
        if (Test-Path $answerIso) { Remove-Item $answerIso -Force -ErrorAction SilentlyContinue }
        $builder = Join-Path $Repo "tools\acceptance\build_answer_media.py"
        if (Test-Path $builder) {
            $buildOutput = & python.exe $builder --source $unattendPath --target $answerIso 2>&1
            Write-Log ("answer media: " + ($buildOutput | Select-Object -Last 1))
        } else {
            Write-Log "the answer media builder is missing"
        }
        if (-not (Test-Path $answerIso)) {
            Write-Log "the answer file media could not be built"
            exit 4
        }
    }

    # -----------------------------------------------------------------------
    # The virtual machine
    # -----------------------------------------------------------------------
    Write-Log ("creating a generation " + $Generation + " virtual machine")
    $vm = New-VM -Name $VmName -Generation $Generation -MemoryStartupBytes ($GuestMemoryMb * 1MB) `
        -SwitchName "Default Switch" -ErrorAction Stop
    if ($Generation -eq 2) {
        try {
            Set-VMFirmware -VMName $VmName -EnableSecureBoot On -ErrorAction SilentlyContinue
        } catch {
            Write-Log ("the secure boot setting could not be changed: " + $_.Exception.Message)
        }
        Write-Log ("secure boot template: " + (Get-VMFirmware -VMName $VmName).SecureBootTemplate)
    }
    Set-VMProcessor -VMName $VmName -Count 4
    Set-VM -VMName $VmName -AutomaticStopAction ShutDown
    Write-Log ("virtual machine created, generation " + $vm.Generation)

    # The disks take the low slots, so that the setup environment sees the
    # target of the installation as its first disk.
    if ($InstallVhdPath -and (Test-Path $InstallVhdPath)) {
        Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
            -ControllerLocation 0 -Path $InstallVhdPath -ErrorAction Stop | Out-Null
        Write-Log "the target disk is attached"
    } else {
        $systemDisk = Join-Path $work "$VmName-system.vhdx"
        if (Test-Path $systemDisk) { Remove-Item $systemDisk -Force -ErrorAction SilentlyContinue }
        New-VHD -Path $systemDisk -SizeBytes ($VhdSizeGb * 1GB) -Dynamic -ErrorAction Stop | Out-Null
        Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
            -ControllerLocation 0 -Path $systemDisk -ErrorAction Stop | Out-Null
        Write-Log "the target disk was created"
    }
    if ($BootVhdPath -and (Test-Path $BootVhdPath)) {
        Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
            -ControllerLocation 1 -Path $BootVhdPath -ErrorAction Stop | Out-Null
        Write-Log "the boot disk is attached"
    }

    # The second disk gives the guest a real second volume, which the cross
    # disk page file migration needs.
    $dataDisk = Join-Path $work "$VmName-data.vhdx"
    if (Test-Path $dataDisk) { Remove-Item $dataDisk -Force -ErrorAction SilentlyContinue }
    New-VHD -Path $dataDisk -SizeBytes ($DataDiskGb * 1GB) -Dynamic -ErrorAction Stop | Out-Null
    Add-VMHardDiskDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
        -ControllerLocation 2 -Path $dataDisk -ErrorAction Stop | Out-Null
    Write-Log "the second disk is attached"

    # The medium carries the images, so it is attached as a device.
    $isoDvd = Add-VMDvdDrive -VMName $VmName -ControllerNumber 0 -ControllerLocation 3 `
        -Path $IsoPath -Passsthru
    if ($answerIso) {
        Add-VMDvdDrive -VMName $VmName -ControllerType SCSI -ControllerNumber 0 `
            -ControllerLocation 3 -Path $answerIso -ErrorAction SilentlyContinue | Out-Null
    }

    if ($Generation -eq 2) {
        # The firmware has to start from the disk that carries the programs,
        # not from the empty disk that the installation is meant for.
        if ($BootVhdPath -and (Test-Path $BootVhdPath)) {
            $bootDrive = Get-VMHardDiskDrive -VMName $VmName |
                Where-Object { $_.Path -eq $BootVhdPath } | Select-Object -First 1
            if ($bootDrive) {
                Set-VMFirmware -VMName $VmName -FirstBootDevice $bootDrive -ErrorAction SilentlyContinue
            }
        }
        $names = @((Get-VMFirmware -VMName $VmName).BootOrder | ForEach-Object { $_.Device })
        Write-Log ("boot order: " + ($names -join " | "))
    }

    Write-Log "starting the virtual machine"
    Start-VM -Name $VmName -ErrorAction Stop

    # -----------------------------------------------------------------------
    # Waiting for the installation
    # -----------------------------------------------------------------------
    # The integration services report that the setup environment is running,
    # and the command channel only answers once the guest operating system is
    # installed.  The two moments are told apart, because the first one only
    # means that the machine started.
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    $started = $false
    $installed = $false
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 30
        $state = (Get-VM -Name $VmName).State.ToString()
        $heartbeat = (Get-VMIntegrationService -VMName $VmName -Name "Heartbeat" `
            -ErrorAction SilentlyContinue).PrimaryStatusDescription
        if ($heartbeat -eq "OK") {
            Write-Log "the setup environment is running"
            $started = $true
            break
        }
        Write-Log ("waiting, state=" + $state + " heartbeat=" + $heartbeat)
    }
    Write-Log ("the machine started=" + $started)
    if (-not $started) {
        Write-Log "the machine never reached the setup environment"
        exit 5
    }

    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 30
        try {
            $guestName = Invoke-Command -VMName $VmName -ScriptBlock { $env:COMPUTERNAME } `
                -ErrorAction Stop
            if ($guestName) {
                Write-Log ("the guest answered as " + $guestName)
                $installed = $true
                break
            }
        } catch {
            # The guest is still installing, so the channel stays closed.
        }
    }
    Write-Log ("the installation finished=" + $installed)
    if (-not $installed) {
        Write-Log "the installation did not finish inside the time that was given"
        exit 6
    }

    # A checkpoint is taken so the high impact steps can be rolled back.
    try {
        Checkpoint-VM -Name $VmName -Name "before acceptance" -ErrorAction Stop
        Write-Log "checkpoint created"
    } catch {
        Write-Log ("could not create the checkpoint: " + $_.Exception.Message)
    }

    # -----------------------------------------------------------------------
    # Running the suites inside the guest
    # -----------------------------------------------------------------------
    Write-Log "copying the source and the release artifacts into the guest"
    $session = New-PSSession -VMName $VmName -ErrorAction SilentlyContinue
    if (-not $session) {
        Write-Log "no PowerShell Direct session could be opened"
        exit 3
    }

    foreach ($folder in @("src", "tools")) {
        Copy-Item -Path (Join-Path $Repo $folder) -Destination "C:\cdm" -ToSession $session -Recurse -Force -ErrorAction SilentlyContinue
    }
    Copy-Item -Path (Join-Path $Repo "release\0.10.5") -Destination "C:\cdm" -ToSession $session -Recurse -Force -ErrorAction SilentlyContinue
    Write-Log "the source, the tools and the release artifacts are in the guest"

    $results = [ordered]@{
        captured_at = (Get-Date).ToString("s")
        guest = $VmName
        generation = $Generation
        os = $null
        suites = @()
        high_impact = @()
    }

    $osInfo = Invoke-Command -VMName $VmName -ScriptBlock {
        $os = Get-CimInstance Win32_OperatingSystem
        [ordered]@{
            caption = $os.Caption
            build = $os.BuildNumber
            version = $os.Version
            architecture = $os.Architecture
            applied_dpi = (Get-ItemProperty "HKCU:\Control Panel\Desktop\WindowMetrics" -ErrorAction SilentlyContinue).AppliedDPI
            sessions = @(query session 2>&1 | Out-String)
            volumes = @(Get-Volume | Where-Object DriveLetter |
                Select-Object DriveLetter, FileSystem, @{n="SizeGB";e={[math]::Round($_.Size/1GB,2)}})
        }
    }
    $results.os = $osInfo
    Write-Log ("guest system: " + $osInfo.caption + " build " + $osInfo.build)

    # The guest needs a Python interpreter with tkinter, because three of the
    # suites create real windows.  The interpreter of the build machine is
    # packed and carried in, so the guest runs the same version.
    Write-Log "packing the interpreter for the guest"
    $pythonArchive = Join-Path $work "guest-python.zip"
    $packer = Join-Path $Repo "tools\acceptance\package_guest_python.ps1"
    if (Test-Path $packer) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $packer -Target $pythonArchive 2>&1 |
            ForEach-Object { Write-Log ("  " + $_) }
    } else {
        Write-Log "the interpreter packer is missing"
    }

    $pythonState = "unavailable"
    if (Test-Path $pythonArchive) {
        Copy-Item -Path $pythonArchive -Destination "C:\cdm\guest-python.zip" -ToSession $session -Force
        $pythonState = Invoke-Command -VMName $VmName -ScriptBlock {
            $ErrorActionPreference = "Continue"
            New-Item -ItemType Directory -Force "C:\cdm\py" | Out-Null
            if (-not (Test-Path "C:\cdm\py\python.exe")) {
                Expand-Archive -Path "C:\cdm\guest-python.zip" -DestinationPath "C:\cdm\py" -Force
            }
            if (Test-Path "C:\cdm\py\python.exe") {
                & "C:\cdm\py\python.exe" -c "import sys, tkinter; print(sys.version.split()[0], tkinter.TkVersion)"
            } else {
                "no interpreter"
            }
        }
        Write-Log ("guest python: " + ($pythonState | Out-String).Trim())
    }
    $guestPython = "C:\cdm\py\python.exe"

    $suites = @(
        "l4_live_acceptance.py",
        "windows_installer_acceptance.py",
        "long_path_content_verification.py",
        "gui_interaction_matrix.py",
        "dpi_real_scaling_acceptance.py",
        "notebook_clipping_check.py"
    )
    foreach ($suite in $suites) {
        if ($pythonState -eq "unavailable") { break }
        Write-Log ("running " + $suite + " in the guest")
        $output = Invoke-Command -VMName $VmName -ScriptBlock {
            param($suiteName, $pythonPath)
            $ErrorActionPreference = "Continue"
            New-Item -ItemType Directory -Force "C:\cdm\guest-evidence" | Out-Null
            $env:PYTHONPATH = "C:\cdm\src"
            Set-Location "C:\cdm"
            & $pythonPath "C:\cdm\tools\acceptance\$suiteName.py" `
                --output "C:\cdm\guest-evidence\$suiteName.json" 2>&1
            $LASTEXITCODE
        } -ArgumentList $suite, $guestPython
        Write-Log ($suite + " finished")
        $results.suites += @{ name = $suite; output = @($output | Select-Object -Last 20) }
    }

    # The high impact verification runs in the guest, where a checkpoint exists.
    Write-Log "running the high impact verification in the guest"
    $impact = Invoke-Command -VMName $VmName -ScriptBlock {
        $env:CDM_CONFIRM = "HIGH-IMPACT-VERIFY"
        $env:CDM_PREPARE_SERVICES = "1"
        $env:CDM_REPORT = "C:\cdm\guest-evidence\high-impact-live-verification.json"
        powershell.exe -NoProfile -ExecutionPolicy Bypass `
            -File "C:\cdm\tools\acceptance\g83_high_impact_live_verification.ps1" 2>&1
    }
    $results.high_impact = @($impact | Select-Object -Last 30)
    Write-Log "the high impact verification finished in the guest"

    # The evidence is read back from the guest.
    New-Item -ItemType Directory -Force (Join-Path $Repo "docs\guest-evidence") | Out-Null
    foreach ($file in @(
        "l4_live_acceptance.json",
        "windows_installer_acceptance.json",
        "gui_interaction_matrix.json",
        "long_path_content_verification.json",
        "dpi_real_scaling_acceptance.json",
        "notebook_clipping_check.json",
        "high-impact-live-verification.json"
    )) {
        $sourceFile = "C:\cdm\guest-evidence\$file"
        $exists = Invoke-Command -VMName $VmName -ScriptBlock {
            param($name) Test-Path $name
        } -ArgumentList $sourceFile
        if ($exists) {
            Copy-Item -Path $sourceFile -Destination "C:\cdm\guest-evidence" -FromSession $session -Force
            Write-Log ("evidence copied back: " + $file)
        } else {
            Write-Log ("evidence missing in the guest: " + $file)
        }
    }
    Remove-PSSession $session

    $results | ConvertTo-Json -Depth 8 | Set-Content `
        -Path (Join-Path $Repo "docs\guest-evidence\guest-run.json") -Encoding UTF8
    Write-Log "the guest acceptance run is complete"

    # The machine is returned to the checkpoint so the next run starts clean.
    try {
        Restore-VMSnapshot -VMName $VmName -Name "before acceptance" -Confirm:$false -ErrorAction Stop
        Write-Log "the guest was restored to the checkpoint"
    } catch {
        Write-Log ("could not restore the checkpoint: " + $_.Exception.Message)
    }
} finally {
    if ($lock) { $lock.Dispose() }
}
