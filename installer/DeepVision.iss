#define AppVersion "0.3.0"

[Setup]
AppId={{1BA14049-29F9-429B-B2BA-3B2769C72BCB}
AppName=Deep Vision
AppVersion={#AppVersion}
AppPublisher=Deep Vision
DefaultDirName={localappdata}\Programs\Deep Vision
DefaultGroupName=Deep Vision
PrivilegesRequired=lowest
OutputDir=..\dist-installer
OutputBaseFilename=DeepVision-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\DeepVision.exe
CloseApplications=yes
ArchitecturesAllowed=x64compatible

[Files]
Source: "..\dist\DeepVision\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Deep Vision"; Filename: "{app}\DeepVision.exe"
Name: "{autodesktop}\Deep Vision"; Filename: "{app}\DeepVision.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"

[Run]
Filename: "{app}\DeepVision.exe"; Description: "Запустить Deep Vision"; Flags: nowait postinstall skipifsilent
