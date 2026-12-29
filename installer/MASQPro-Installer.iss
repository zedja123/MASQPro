;=============================================================================
; MASQPro Installer (Minimal Bootstrap)
;=============================================================================

#define MyAppName "MASQPro"
; .github/workflows/installers.yml gives the version and the folder with all files of the game.
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef GameDir
  #define GameDir "..\bin\release"
#endif
#define MyAppPublisher "Masquerena's Club"
#define MyAppURL "https://github.com/zedja123/MASQPro"
#define MyAppExeName "MASQPro.exe"

[Setup]

AppId={{A38A94F4-B0A6-43A8-8A5F-9F25A9B0F7B1}

AppName={#MyAppName}
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
VersionInfoProductTextVersion={#MyAppVersion}

AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

DefaultDirName={sd}\MASQPro
DefaultGroupName=MASQPro

OutputDir=Output
OutputBaseFilename=MASQProSetup

Compression=lzma2
SolidCompression=yes
WizardStyle=modern

PrivilegesRequired=admin

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

SetupIconFile=masqpro.ico
UninstallDisplayIcon={app}\MASQPro.exe

CloseApplications=yes
CloseApplicationsFilter=MASQPro.exe

DisableProgramGroupPage=yes

UsePreviousAppDir=yes
UsePreviousLanguage=yes
UsePreviousTasks=yes

[Languages]

Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]

Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Dirs]

Name: "{app}"
Name: "{app}\config"
Name: "{app}\textures"
Name: "{app}\fonts"

[Files]

;=====================================================
; Release
;=====================================================

; Whoever installs over an earlier version keeps the settings.
Source: "{#GameDir}\*"; Excludes: "\config\system.conf"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#GameDir}\config\system.conf"; DestDir: "{app}\config"; Flags: onlyifdoesntexist

[Icons]

Name: "{group}\MASQPro"; Filename: "{app}\MASQPro.exe"

Name: "{autodesktop}\MASQPro"; Filename: "{app}\MASQPro.exe"; Tasks: desktopicon

[Run]

Filename: "{app}\MASQPro.exe"; \
Description: "Executar MASQPro"; \
Flags: postinstall nowait skipifsilent