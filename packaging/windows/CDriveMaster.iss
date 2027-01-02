#define AppName "C Drive Master"
#ifndef AppVersion
  #define AppVersion "0.10.6"
#endif
#define AppPublisher "C Drive Master"
#define AppExeName "CDriveMaster.exe"

[Setup]
AppId={{D9E5A4D7-7D4D-4B7A-93E7-1B6C0F0A9201}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\C Drive Master
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\..\dist
OutputBaseFilename=CDriveMaster-{#AppVersion}-Windows-x64-Setup
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\CDriveMaster.exe

[Files]
Source: "..\..\dist\CDriveMaster\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\启动 C Drive Master.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\安全瘦身中心.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\CDriveMaster-CleanupCenter\*"; DestDir: "{app}\CleanupCenter"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\C Drive Master"; Filename: "{app}\CDriveMaster.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\C Drive Master"; Filename: "{app}\CDriveMaster.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autoprograms}\C Drive Master 安全瘦身中心"; Filename: "{app}\CleanupCenter\CDriveMaster-CleanupCenter.exe"; WorkingDir: "{app}"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加快捷方式："

[Run]
Filename: "{app}\CDriveMaster.exe"; Description: "启动 C Drive Master"; Flags: postinstall nowait skipifsilent
