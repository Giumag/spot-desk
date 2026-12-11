; CI-only experiment. Not a release installer.
#ifndef DiagnosticBuild
  #error This script is restricted to the disposable installer diagnostic.
#endif

[Setup]
AppId={{E420C61D-8F70-4DB9-A6A9-D3F2ECF592B7}
AppName=SpotDesk Installer Diagnostic
AppVersion=0.1.0-dev
DefaultDirName={localappdata}\Programs\SpotDesk-Installer-Diagnostic
DefaultGroupName=SpotDesk Installer Diagnostic
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\..\dist\installer-diagnostic
OutputBaseFilename=SpotDesk-Installer-Diagnostic
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\SpotDeskProbe.exe
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Files]
Source: "..\..\dist\SpotDeskProbe\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\SpotDesk Installer Diagnostic"; Filename: "{app}\SpotDeskProbe.exe"; WorkingDir: "{app}"
