[Setup]
AppName=MacroPad
AppVersion=1.0
DefaultDirName={autopf}\MacroPad
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=MacroPad.ico
UninstallDisplayIcon={app}\MacroPad.exe
OutputDir=installer
OutputBaseFilename=MacroPad_Setup
CloseApplications=force
UsedUserAreasWarning=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "dist\MacroPad\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MacroPad"; Filename: "{app}\MacroPad.exe"
Name: "{autodesktop}\MacroPad"; Filename: "{app}\MacroPad.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "MacroPad"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\MacroPad.exe"; Description: "Launch MacroPad"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM MacroPad.exe"; Flags: runhidden; RunOnceId: "StopMacroPad"