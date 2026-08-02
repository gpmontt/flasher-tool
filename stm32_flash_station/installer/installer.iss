; ============================================================
;  Inno Setup 6 - STM32F4 Flashing Station installer
;
;  - Bundles the PyInstaller onefile output (dist\).
;  - Detects whether the J-Link Software Pack is already installed.
;  - If NOT, runs SEGGER's installer (which brings the DLL and, importantly,
;    the probe's USB driver).
;
;  Compile with the Inno Setup IDE or:
;      iscc installer.iss
;  (Requires the onefile build in dist\ to exist: run build.bat first.)
;  LICENSING NOTE: review SEGGER's terms before redistributing their installer.
;  For internal/test use, place the .exe in installer\redist\.
; ============================================================

#define AppName        "STM32 Flash Station"
#define AppVersion     "1.0.0"
#define AppExe         "stm32flasher.exe"
; PyInstaller onefile output folder (holds stm32flasher.exe + configuration.cfg
; + firmware\, as arranged by build.bat). Relative to this .iss.
#define DistDir        "..\dist"
; SEGGER installer that YOU place in installer\redist\.
; Adjust the exact name to the file you downloaded from segger.com.
#define JLinkSrc       "redist\JLink_Windows_x86_64.exe"
#define JLinkExe       "JLink_Windows_x86_64.exe"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
; Installs OUTSIDE Program Files so the app can write the CSV next to the
; executable without needing admin rights on every run.
DefaultDirName={sd}\STM32FlashStation
DisableDirPage=no
DefaultGroupName={#AppName}
OutputBaseFilename=STM32FlashStation-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
; Admin needed to install the J-Link driver.
PrivilegesRequired=admin
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
; The whole app (single .exe + configuration.cfg + firmware\).
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; J-Link installer, only if needed. Deleted after install.
Source: "{#JLinkSrc}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsJLink

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\Edit configuration"; Filename: "notepad.exe"; Parameters: """{app}\configuration.cfg"""
Name: "{group}\View CSV log"; Filename: "{app}\flash_log.csv"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Run]
; --- J-Link installation (only if NeedsJLink) ---
; By default it runs with SEGGER's normal UI (reliable): the operator clicks
; through once. StatusMsg reports what's happening.
Filename: "{tmp}\{#JLinkExe}"; \
    StatusMsg: "Installing SEGGER J-Link (USB driver + DLL)..."; \
    Flags: waituntilterminated; \
    Check: NeedsJLink
;
; --- SILENT alternative (optional) ---
; SEGGER's installer is InstallBuilder-based. The exact flags change between
; versions: VERIFY them by running "JLink_Windows_x86_64.exe --help".
; A common pattern is:
;   Parameters: "--mode unattended --unattendedmodeui minimal"
; If it works, comment the line above and uncomment this one:
; Filename: "{tmp}\{#JLinkExe}"; Parameters: "--mode unattended --unattendedmodeui minimal"; \
;     StatusMsg: "Installing SEGGER J-Link silently..."; \
;     Flags: waituntilterminated; Check: NeedsJLink

; --- Run the app when finished ---
Filename: "{app}\{#AppExe}"; Description: "Run {#AppName} now"; \
    Flags: nowait postinstall skipifsilent

[Code]
{ Returns True if the J-Link Software Pack is already installed. }
function JLinkInstalled(): Boolean;
begin
  { Typical SEGGER pack paths in recent versions. }
  Result := FileExists(ExpandConstant('{autopf}\SEGGER\JLink\JLinkARM.dll'))
         or FileExists(ExpandConstant('{autopf}\SEGGER\JLink\JLink_x64.dll'))
         or RegKeyExists(HKLM, 'SOFTWARE\SEGGER\J-Link');
end;

function NeedsJLink(): Boolean;
begin
  Result := not JLinkInstalled();
end;

{ Warn if the J-Link installer wasn't bundled but is needed. }
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and NeedsJLink() then
  begin
    if not FileExists(ExpandConstant('{tmp}\{#JLinkExe}')) then
      MsgBox('J-Link is not installed and its installer was not bundled.' + #13#10 +
             'Download it from segger.com (J-Link Software and Documentation Pack) ' +
             'and install it before using the application.', mbInformation, MB_OK);
  end;
end;
