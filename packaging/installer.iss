; Inno Setup script for Coach LMU (build: ISCC /DAppVersion=x.y.z packaging\installer.iss).
; Per-user install, no administrator rights; user data in %APPDATA%\CoachLMU is never touched.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{F5CF1775-7F6C-49D8-9F1C-7E1F87E8A334}
AppName=Coach LMU
AppVersion={#AppVersion}
AppVerName=Coach LMU {#AppVersion}
AppPublisher=Coach LMU
DefaultDirName={autopf}\Coach LMU
DefaultGroupName=Coach LMU
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist-installer
OutputBaseFilename=CoachLMU-Setup-{#AppVersion}
SetupIconFile=coach_lmu.ico
UninstallDisplayIcon={app}\CoachLMU.exe
UninstallDisplayName=Coach LMU
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un'icona sul desktop"; GroupDescription: "Icone aggiuntive:"

[Files]
Source: "..\dist\CoachLMU\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\USER_GUIDE.md"; DestDir: "{app}"; DestName: "Guida di Coach LMU.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Coach LMU"; Filename: "{app}\CoachLMU.exe"
Name: "{group}\Guida di Coach LMU"; Filename: "{app}\Guida di Coach LMU.txt"
Name: "{group}\Disinstalla Coach LMU"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Coach LMU"; Filename: "{app}\CoachLMU.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CoachLMU.exe"; Description: "Avvia Coach LMU"; Flags: nowait postinstall skipifsilent
; started from the app's own update button: open the new version again
Filename: "{app}\CoachLMU.exe"; Flags: nowait; Check: IsAppUpdate

[Code]
function IsAppUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:UPDATE|0}') = '1');
end;
