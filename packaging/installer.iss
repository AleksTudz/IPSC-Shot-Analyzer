; Inno Setup script for IPSC Shot Analyzer.
; Turns the PyInstaller folder build into one Setup .exe: the person downloads that single file,
; runs it, and the app is installed with a Start-menu entry. Nothing else to fetch or install.
;
; Build with:  iscc /DAppVersion=1.5.0 packaging\installer.iss
; (the GitHub workflow does this automatically)

#ifndef AppVersion
  #define AppVersion "1.5.0"
#endif
#define AppName "IPSC Shot Analyzer"
#define AppExe "IPSC Shot Analyzer.exe"

[Setup]
AppId={{7B1E6F2C-2E3A-4C77-9D41-5C0B2A9E7F10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=IPSC-Shot-Analyzer-{#AppVersion}-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; a per-user install needs no administrator, which is what most people want
PrivilegesRequiredOverridesAllowed=dialog
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
; The Setup .exe carries the app's own icon. Without this it ships with Inno's generic
; installer icon, so the thing in the downloads folder looks like nothing to do with us -
; which matters most for an unsigned installer people are already being warned about.
SetupIconFile=..\assets\icon.ico
; the payload is large; show the person what is happening
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a shortcut on the Desktop"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; settings, saved shooters and what the AI has learned live in the user's app data and are left
; alone on uninstall, so reinstalling keeps them
Type: dirifempty; Name: "{app}"
