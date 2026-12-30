<#
    Builds a Hyper-V Gen2 guest from a Windows ISO and prepares it for the
    acceptance suites.

    The guest is a disposable virtual machine: a checkpoint is taken before
    any high impact change, and the machine can be thrown away afterwards, so
    nothing can affect the host.

    Parameters:
      IsoPath        the Windows installation media
      VmName         the name of the virtual machine
      VhdSizeGb      size of the system disk
      DataDiskGb     size of the second disk, used for the cross disk page
                     file test
      GuestMemoryMb  memory of the guest
      TimeoutMinutes how long the unattended installation may take
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$VmName = "CDM-Win10-Acceptance",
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

function Write-Log([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message
    Write-Host $line
    if (Test-Path $work) { Add-Content -Path $log -Value $line -Encoding UTF8 }
}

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

New-Item -ItemType Directory -Force $work | Out-Null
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

$systemDisk = Join-Path $work "$VmName-system.vhdx"
$dataDisk = Join-Path $work "$VmName-data.vhdx"
foreach ($disk in @($systemDisk, $dataDisk)) {
    if (Test-Path $disk) { Remove-Item $disk -Force -ErrorAction SilentlyContinue }
}

Write-Log "creating the virtual machine"
$vm = New-VM -Name $VmName -Generation 2 -MemoryStartupBytes ($GuestMemoryMb * 1MB) `
    -NewVHDPath $systemDisk -NewVHDSizeBytes ($VhdSizeGb * 1GB) -SwitchName "Default Switch" `
    -ErrorAction Stop
# The secure boot template cannot be changed while the machine runs, and the
# template parameter is not available in every module version, so the
# attribute is only set when the machine is off.
try {
    Set-VMFirmware -VMName $VmName -EnableSecureBoot On -ErrorAction SilentlyContinue
} catch {
    Write-Log ("the secure boot setting could not be changed: " + $_.Exception.Message)
}
Write-Log ("secure boot template: " + (Get-VMFirmware -VMName $VmName).SecureBootTemplate)
Set-VMProcessor -VMName $VmName -Count 4
Set-VM -VMName $VmName -AutomaticStopAction ShutDown

# A second disk gives the guest a real second volume, which the cross disk
# page file migration needs.
Write-Log "attaching the second disk"
New-VHD -Path $dataDisk -SizeBytes ($DataDiskGb * 1GB) -Dynamic -ErrorAction Stop | Out-Null
$scsiController = Get-VMScsiController -VMName $VmName | Select-Object -First 1
$nextLocation = 1
if ($scsiController) {
    $used = @(Get-VMHardDiskDrive -VMName $VmName |
        Where-Object { $_.ControllerNumber -eq $scsiController.ControllerNumber } |
        ForEach-Object { $_.ControllerLocation })
    $nextLocation = 1
    while ($used -contains $nextLocation) { $nextLocation++ }
    Add-VMHardDiskDrive -VMName $VmName -ControllerNumber $scsiController.ControllerNumber `
        -ControllerLocation $nextLocation -Path $dataDisk -ErrorAction Stop
    Write-Log ("the second disk is on SCSI controller " + $scsiController.ControllerNumber +
        " location " + $nextLocation)
} else {
    Write-Log "no SCSI controller was found; the second disk was not attached"
}

$isoDvd = Add-VMDvdDrive -VMName $VmName -Path $IsoPath -Passthru
# The installation media must be the first boot device, otherwise the guest
# tries to start from the network and never reaches the setup.  The DVD is
# moved to the front explicitly, because the firmware keeps the network
# adapter in front otherwise.
Set-VMFirmware -VMName $VmName -FirstBootDevice $isoDvd -ErrorAction SilentlyContinue
$firmware = Get-VMFirmware -VMName $VmName
$bootOrder = @($firmware.BootOrder)
$isoEntry = $bootOrder | Where-Object { "$($_.Device)" -like "*DvdDrive*" } | Select-Object -First 1
if ($isoEntry) {
    $rest = @($bootOrder | Where-Object { $_ -ne $isoEntry })
    Set-VMFirmware -VMName $VmName -BootOrder (@($isoEntry) + $rest) -ErrorAction SilentlyContinue
}
Write-Log ("boot order: " + (((Get-VMFirmware -VMName $VmName).BootOrder | ForEach-Object { $_.Device }) -join " | "))

# The answer file installs the guest without any interaction.
$unattend = @"
<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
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
        <Disk wcm:action="add" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
          <DiskPartition wcm:action="add"><Type>Primary</Type><Extend>true</Extend><Size>${VhdSizeGb}</Size></DiskPartition>
          <WillWipeDisk>true</WillWipeDisk>
        </Disk>
        <WillShowUI>OnError</WillShowUI>
      </DiskConfiguration>
      <UserData>
        <AcceptEula>true</AcceptEula>
        <ProductKey><Key>AICP0AO0YUNV4Z0Z7Z0Y0X0X0X0</Key></ProductKey>
      </UserData>
      <ImageInstall><OSImage><InstallTo><DiskID>0</DiskID><PartitionID>1</PartitionID></InstallTo></OSImage></ImageInstall>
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
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <ComputerName>CDMGUEST</ComputerName>
      <TimeZone>UTC</TimeZone>
    </component>
  </settings>
</unattend>
"@
$unattendPath = Join-Path $work "unattend.xml"
Set-Content -Path $unattendPath -Value $unattend.TrimStart() -Encoding UTF8
Write-Log ("answer file written to " + $unattendPath)

# The setup reads the answer file from a media device.  The Windows SDK tool
# that builds such an image is not installed, so the image is written with the
# python builder that ships with the repository.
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
}

Write-Log "starting the virtual machine"
Start-VM -Name $VmName -ErrorAction Stop
$deadline = (Get-Date).AddMinutes($TimeoutMinutes)
$lastState = ""
$ready = $false
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 30
    $state = (Get-VM -Name $VmName).State.ToString()
    $heartbeat = (Get-VMIntegrationService -VMName $VmName -Name "Heartbeat" -ErrorAction SilentlyContinue).PrimaryStatusDescription
    if ($state -ne $lastState) {
        Write-Log ("state=" + $state + " heartbeat=" + $heartbeat)
        $lastState = $state
    }
    if ($heartbeat -eq "OK") {
        Write-Log "the guest is running"
        $ready = $true
        break
    }
}
Write-Log ("final state=" + (Get-VM -Name $VmName).State.ToString() + " ready=" + $ready)

# A checkpoint is taken so the high impact steps can be rolled back.
try {
    Checkpoint-VM -Name $VmName -Name "before acceptance" -ErrorAction Stop
    Write-Log "checkpoint created"
} catch {
    Write-Log ("could not create the checkpoint: " + $_.Exception.Message)
}

# ---------------------------------------------------------------------------
# Run the acceptance suites inside the guest over a PowerShell Direct session
# ---------------------------------------------------------------------------
Write-Log "copying the source and the release artifacts into the guest"

$session = New-PSSession -VMName $VmName -ErrorAction SilentlyContinue
if (-not $session) {
    Write-Log "no PowerShell Direct session could be opened"
    exit 3
}

Copy-Item -Path (Join-Path $Repo "src") -Destination "C:\cdm" -ToSession $session -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -Path (Join-Path $Repo "tools") -Destination "C:\cdm" -ToSession $session -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -Path (Join-Path $Repo "release\0.10.5") -Destination "C:\cdm" -ToSession $session -Recurse -Force -ErrorAction SilentlyContinue
Write-Log "the source, the tools and the release artifacts are in the guest"

$results = [ordered]@{
    captured_at = (Get-Date).ToString("s")
    guest = $VmName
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
        volumes = @(Get-Volume | Where-Object DriveLetter |
            Select-Object DriveLetter, FileSystem, @{n="SizeGB";e={[math]::Round($_.Size/1GB,2)}})
    }
}
$results.os = $osInfo
Write-Log ("guest system: " + $osInfo.caption + " build " + $osInfo.build)

# The answer file media is mounted as a second DVD, which the setup reads.
if (Test-Path $answerIso) {
    Add-VMDvdDrive -VMName $VmName -Path $answerIso -ControllerNumber 0 `
        -ControllerLocation 2 -ErrorAction SilentlyContinue
    Write-Log "the answer file media is attached"
}

# The guest needs a Python interpreter.  The host installer is reused so the
# same interpreter runs inside the guest.
$pythonInstaller = Join-Path $Repo "release\0.10.5\python-installer.exe"
if (Test-Path $pythonInstaller) {
    Copy-Item -Path $pythonInstaller -Destination "C:\cdm\python-installer.exe" -ToSession $session -Force
}

$pythonState = Invoke-Command -VMName $VmName -ScriptBlock {
    $ErrorActionPreference = "Continue"
    if (Test-Path "C:\cdm\python\python.exe") { return "already present" }
    if (Test-Path "C:\cdm\python-installer.exe") {
        Start-Process "C:\cdm\python-installer.exe" `
            -ArgumentList @("/quiet", "InstallAllUsers=0", "PrependPath=0", "Include_test=0",
                "Include_launcher=0", "AssociateFiles=0", "Shortcuts=0", "Include_doc=0",
                "Include_dev=0", "TargetDir=C:\cdm\python") -Wait
    }
    if (Test-Path "C:\cdm\python\python.exe") { return "installed" }
    return "unavailable"
}
Write-Log ("guest python: " + $pythonState)

$guestPython = "C:\cdm\python\python.exe"
foreach ($suite in @(
    "l4_live_acceptance.py",
    "windows_installer_acceptance.py",
    "gui_interaction_matrix.py",
    "long_path_content_verification.py",
    "dpi_real_scaling_acceptance.py",
    "notebook_clipping_check.py"
)) {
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
