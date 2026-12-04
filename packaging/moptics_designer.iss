; Inno-Setup-Skript des moptics Designers (Inno Setup 6.7).
; Aufruf über build_release.ps1:
;   ISCC.exe /DAppVersion=0.1.0a1 /DDistDir=…\dist\moptics-designer
;            /DOutDir=…\release moptics_designer.iss
;
; Installation ohne Adminrechte (nur für den angemeldeten Nutzer) nach
; %LOCALAPPDATA%\Programs\moptics Designer, Startmenü, optional Desktop,
; Dateityp .mdesign im Nutzerzweig der Registry (HKCU\Software\Classes),
; Deinstallation über „Apps“ in den Windows-Einstellungen.

#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#ifndef DistDir
  #error DistDir fehlt (PyInstaller-Ordner moptics-designer)
#endif
#ifndef OutDir
  #define OutDir "."
#endif

; /DDemo=1 (build_release.ps1 -Profil demo): öffentliche Demo mit eigenem
; Namen und eigener AppId, damit Demo und Alpha nebeneinander installiert
; werden können; dazu die Lizenzseite (LICENSE.txt im Quellbaum).
#ifdef Demo
  #define AppName "moptics Designer Demo"
  #define ProgId "moptics.DesignerDemo.mdesign"
  #define SetupName "moptics-designer-demo"
#else
  #define AppName "moptics Designer"
  #define ProgId "moptics.Designer.mdesign"
  #define SetupName "moptics-designer"
#endif
#define AppExe "moptics-designer.exe"

[Setup]
; AppId nie ändern: daran erkennt Windows Updates und Deinstallation
#ifdef Demo
AppId={{3310D7F8-14DD-4E1E-BB01-025362AB874F}
AppComments=Optikdesign, Demo mit höchstens 6 Flächen
LicenseFile=..\LICENSE.txt
#else
AppId={{216464AC-8EE5-435B-8399-4E0074FE0678}
AppComments=Optikdesign für die Lehre (Alpha)
#endif
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=HAW Kiel, Thomas Rinder
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutDir}
OutputBaseFilename={#SetupName}-{#AppVersion}-setup
Compression=lzma2/ultra64
SolidCompression=yes
; eigener 64-Bit-Prozess für LZMA: ISCC selbst ist 32 Bit und läuft mit
; ultra64 und mehreren Threads sonst in „Out of memory“
LZMAUseSeparateProcess=yes
WizardStyle=modern
ChangesAssociations=yes
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion}
CloseApplications=yes
#ifexist "moptics.ico"
SetupIconFile=moptics.ico
#endif

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.AssocTask=.mdesign-Dateien mit {#AppName} öffnen
en.AssocTask=Open .mdesign files with {#AppName}
de.FileTypeName=moptics-Design
en.FileTypeName=moptics design

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "assoc"; Description: "{cm:AssocTask}"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; alte Programmdateien bei Updates entfernen (nicht die Nutzerdaten)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; HKA = HKCU bei Installation ohne Adminrechte
Root: HKA; Subkey: "Software\Classes\.mdesign"; ValueType: string; ValueName: ""; ValueData: "{#ProgId}"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.mdesign\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueName: ""; ValueData: "{cm:FileTypeName}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".mdesign"; ValueData: ""; Flags: uninsdeletekey

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
