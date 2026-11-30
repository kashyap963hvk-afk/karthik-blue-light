[Setup]
AppName=Karthik Blue Light
AppVersion=1.0.0
AppPublisher=Karthik Kashyap HV
DefaultDirName={autopf}\Karthik Blue Light
DefaultGroupName=Karthik Blue Light
OutputDir=installer
OutputBaseFilename=KarthikBlueLight-Setup
Compression=lzma
SolidCompression=yes
PrivilegesRequired=lowest
WizardStyle=modern
[Files]
Source: "dist\Karthik Blue Light.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\Karthik Blue Light"; Filename: "{app}\Karthik Blue Light.exe"
Name: "{autodesktop}\Karthik Blue Light"; Filename: "{app}\Karthik Blue Light.exe"; Tasks: desktopicon
Name: "{group}\Uninstall Karthik Blue Light"; Filename: "{uninstallexe}"
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
[Run]
Filename: "{app}\Karthik Blue Light.exe"; Description: "Launch Karthik Blue Light"; Flags: nowait postinstall skipifsilent
