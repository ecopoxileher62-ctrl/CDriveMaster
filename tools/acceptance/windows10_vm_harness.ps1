<#
    Hyper-V harness that builds a disposable Windows 10 x64 virtual machine,
    installs the product inside it, runs the full acceptance suite and then the
    high impact governance verification with a real checkpoint rollback.

    The guest is driven through PowerShell Direct, so no network configuration
    inside the guest is required.  Everything the guest produces is copied back
    to the host as evidence.

    Requirements on the host:
      * Hyper-V enabled (Get-VM must work)
      * A Windows 10 x64 ISO (Windows 10 22H2 is verified)
      * PowerShell Direct requires the guest to run Windows 10/11 Pro or higher

    Usage:
      powershell -ExecutionPolicy Bypass -File tools\acceptance\windows10_vm_harness.ps1 `
        -IsoPath D:\iso\Win10.iso -EvidenceDir D:\evidence -RunHighImpact
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$IsoPath,
    [string]$EvidenceDir = "$env:USERPROFILE\Desktop\cdm-vm-evidence",
    [string]$VmName = "CDM-Win10-Acceptance",
    [string]$VhdRoot = "D:\cdm-vms",
    [int]$VmMemoryGb = 4,
    [int]$VmCpus = 2,
    [int]$VhdSizeGb = 48,
    [int]$InstallTimeoutMinutes = 90,
    [switch]$RunHighImpact,
    [string]$PythonInstallerUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$EvidenceDir = Join-Path $EvidenceDir (Get-Date -Format "yyyyMMdd-HHmmss")
New-Item -ItemType Directory -Force $EvidenceDir | Out-Null

function Write-Step([string]$message) {
    Write-Host ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message)
    Add-Content -Path (Join-Path $EvidenceDir "harness.log") -Value ("[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $message)
}

function Save-Json($object, [string]$name) {
    $path = Join-Path $EvidenceDir $name
    $object | ConvertTo-Json -Depth 8 | Set-Content -Path $path -Encoding UTF8
    Write-Step "evidence written: $name"
    return $path
}

# 1) preflight --------------------------------------------------------------
if (-not (Get-Command Get-VM -ErrorAction SilentlyContinue)) {
    throw "Hyper-V is not available on this host. Enable it with: Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All"
}
if (-not (Test-Path $IsoPath)) { throw "Windows ISO not found: $IsoPath" }
New-Item -ItemType Directory -Force $VhdRoot | Out-Null
$existing = Get-VM -Name $VmName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Step "removing the previous virtual machine $VmName"
    Stop-VM -Name $VmName -Force -ErrorAction SilentlyContinue
    Remove-VM -Name $VmName -Force
    Get-ChildItem $VhdRoot -Filter "$VmName*" -ErrorAction SilentlyContinue | Remove-Item -Force -Recurse
}

# 2) unattended installation answer file ----------------------------------
$unattendPath = Join-Path $EvidenceDir "unattend.xml"
$password = "CdmVm#2026!Accept"
$unattend = @"
<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <SetupUILanguage><UILanguage>zh-CN</UILanguage></SetupUILanguage>
      <InputLocale>0804:00000804</InputLocale>
      <SystemLocale>0804:00000804</SystemLocale>
      <UILanguage>0804:00000804</UILanguage>
      <UserLocale>0804:00000804</UserLocale>
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <DiskConfiguration>
        <Disk wcm:action="add">
          <DiskPartition wcm:action="add"><Type>Primary</Type><Extend>true</Extend><Size>${VhdSizeGb}</Size></DiskPartition>
          <WillWipeDisk>true</WillWipeDisk>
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
      <ComputerName>CDM-Win10</ComputerName>
      <TimeZone>China Standard Time</TimeZone>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
      <OOBE>
        <HideEULAPage>true</HideEULAPage>
        <HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
        <ProtectYourPC>3</ProtectYourPC>
        <SkipMachineOOBE>true</SkipMachineOOBE>
        <SkipUserOOBE>true</SkipUserOOBE>
      </OOBE>
      <UserAccounts>
        <LocalAccounts>
          <LocalAccount wcm:action="add">
            <Name>cdmtest</Name>
            <Group>Administrators</Group>
            <Password><Value>$password</Value><PlainText>true</PlainText></Password>
          </LocalAccount>
        </LocalAccounts>
      </UserAccounts>
      <AutoLogon>
        <Enabled>true</Enabled>
        <Username>cdmtest</Username>
        <Password><Value>$password</Value><PlainText>true</PlainText></Password>
        <LogonCount>2</LogonCount>
      </AutoLogon>
    </component>
  </settings>
</unattend>
"@
Set-Content -Path $unattendPath -Value $unattend.TrimStart() -Encoding UTF8

# 3) create the virtual machine --------------------------------------------
$vhdPath = Join-Path $VhdRoot "$VmName.vhdx"
Write-Step "creating the virtual machine $VmName"
$vm = New-VM -Name $VmName -Generation 2 -MemoryStartupBytes ($VmMemoryGb * 1GB) `
    -NewVHDPath $vhdPath -NewVHDSizeBytes ($VhdSizeGb * 1GB) -SwitchName "Default Switch" `
    -ErrorAction Stop
Set-VMProcessor -VMName $VmName -Count $VmCpus
$isoDvd = Add-VMDvd -VMName $VmName -Path $IsoPath -Passthru
Set-VMFirmware -VMName $VmName -FirstBootDevice $isoDvd
Set-VMFirmware -VMName $VmName -EnableSecureBoot On
Set-VM -Name $VmName -AutomaticStopAction ShutDown -CheckpointType Standard
Enable-VMIntegration -VMName $VmName -EnableDynamicMemory -ErrorAction SilentlyContinue

# 4) start and wait for the installation ------------------------------------
Write-Step "starting the guest; installation can take up to $InstallTimeoutMinutes minutes"
Start-VM -Name $VmName | Out-Null
$deadline = (Get-Date).AddMinutes($InstallTimeoutMinutes)
$guestReady = $false
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 30
    try {
        $session = Invoke-Command -VMName $VmName -Credential (New-Object System.Management.Automation.PSCredential(
            "cdmtest", (ConvertTo-SecureString $password -AsPlainText -Force))) `
            -ScriptBlock { (Get-CimInstance Win32_OperatingSystem).Caption } -ErrorAction Stop
        Write-Step "guest responded: $session"
        $guestReady = $true
        break
    } catch {
        Write-Step "guest not ready yet: $($_.Exception.Message.Split([Environment]::NewLine)[0])"
    }
}
if (-not $guestReady) { throw "The guest did not finish installing in time. Evidence kept in $EvidenceDir" }

$credential = New-Object System.Management.Automation.PSCredential(
    "cdmtest", (ConvertTo-SecureString $password -AsPlainText -Force))

# 5) checkpoint before any change ------------------------------------------
$checkpoint = Checkpoint-VM -Name $VmName -SnapshotName "before-high-impact"
Write-Step "checkpoint created: $($checkpoint.Name)"

# 6) install Python and copy the product ------------------------------------
Write-Step "installing Python inside the guest"
$installer = Join-Path $EvidenceDir "python-installer.exe"
Invoke-WebRequest -Uri $PythonInstallerUrl -OutFile $installer -UseBasicParsing
Copy-Item -Path $installer -Destination "C:\Windows\Temp\python-installer.exe" -ToSession (New-PSSession -VMName $VmName -Credential $credential)
Invoke-Command -VMName $VmName -Credential $credential -ScriptBlock {
    Start-Process "C:\Windows\Temp\python-installer.exe" -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait
} | Out-Null

Write-Step "copying the repository into the guest"
$guestRepo = "C:\cdm"
Invoke-Command -VMName $VmName -Credential $credential -ScriptBlock {
    param($target) New-Item -ItemType Directory -Force $target | Out-Null
} -ArgumentList $guestRepo
foreach ($item in @("src", "tools", "packaging", "docs")) {
    Copy-Item -Path (Join-Path $repo $item) -Destination $guestRepo -ToSession (New-PSSession -VMName $VmName -Credential $credential) -Recurse -Force
}
Copy-Item -Path (Join-Path $repo "pyproject.toml") -Destination $guestRepo -ToSession (New-PSSession -VMName $VmName -Credential $credential) -Force

# 7) run the acceptance suites inside the guest -----------------------------
$suites = [ordered]@{
    "l4_live_acceptance" = "tools\acceptance\l4_live_acceptance.py"
    "windows_installer_acceptance" = "tools\acceptance\windows_installer_acceptance.py"
    "gui_interaction_matrix" = "tools\acceptance\gui_interaction_matrix.py"
}
$suiteResults = [ordered]@{}
foreach ($name in $suites.Keys) {
    Write-Step "running $name inside the guest"
    $command = "cd C:\cdm; `$env:PYTHONPATH='C:\cdm\src'; python $($suites[$name]) --output `"C:\cdm\docs\$name.json`""
    $output = Invoke-Command -VMName $VmName -Credential $credential -ScriptBlock {
        param($cmd) Invoke-Expression $cmd 2>&1 | Out-String
    } -ArgumentList $command
    $suiteResults[$name] = $output
    Save-Json $output "$name-output.json"
}

# 8) high impact governance with rollback ----------------------------------
if ($RunHighImpact) {
    Write-Step "running the high impact verification inside the guest"
    Copy-Item -Path (Join-Path $repo "tools\acceptance\g83_high_impact_live_verification.ps1") `
        -Destination "C:\cdm\g83_high_impact_live_verification.ps1" `
        -ToSession (New-PSSession -VMName $VmName -Credential $credential) -Force
    $highImpact = Invoke-Command -VMName $VmName -Credential $credential -ScriptBlock {
        $env:CDM_CONFIRM = "HIGH-IMPACT-VERIFY"
        $env:CDM_REPORT = "C:\cdm\high-impact-live-verification.json"
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\cdm\g83_high_impact_live_verification.ps1" 2>&1 | Out-String
    }
    Save-Json $highImpact "high-impact-output.json"
    Copy-Item -Path "C:\cdm\high-impact-live-verification.json" -Destination (Join-Path $EvidenceDir "high-impact-live-verification.json") `
        -FromSession (New-PSSession -VMName $VmName -Credential $credential) -Force -ErrorAction SilentlyContinue
}

# 9) copy the evidence back ------------------------------------------------
Write-Step "copying the evidence back to the host"
foreach ($name in $suites.Keys) {
    Copy-Item -Path "C:\cdm\docs\$name.json" -Destination (Join-Path $EvidenceDir "$name.json") `
        -FromSession (New-PSSession -VMName $VmName -Credential $credential) -Force -ErrorAction SilentlyContinue
}

# 10) checkpoint rollback proof -------------------------------------------
Write-Step "restoring the checkpoint to prove the rollback path"
Stop-VM -Name $VmName -Force
Restore-VMSnapshot -VMName $VmName -Name $checkpoint.Name -Confirm:$false
Start-VM -Name $VmName | Out-Null
Start-Sleep -Seconds 60
$afterRollback = Invoke-Command -VMName $VmName -Credential $credential -ScriptBlock {
    [ordered]@{
        hibernation = (powercfg /a | Out-String)
        pagefile = (Get-CimInstance Win32_PageFileUsage | Select-Object Name, AllocatedBaseSize | ConvertTo-Json -Compress)
        automatic_pagefile = (Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile
        restore_points = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue).Count
        shadow_storage = (vssadmin list shadowstorage | Out-String)
    }
} -ErrorAction SilentlyContinue
Save-Json $afterRollback "state-after-checkpoint-rollback.json"

Write-Step "harness finished; evidence in $EvidenceDir"
Write-Host "EVIDENCE_DIR=$EvidenceDir"
