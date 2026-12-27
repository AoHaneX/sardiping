; Inno Setup script for the Windows installer of SardiPing.
; Built by scripts/build_windows.ps1, which passes AppVersion, OutputBaseName, SourceDir, OutputDir and IconFile.
; Saved as UTF-8 with BOM so that Inno Setup reads the French messages correctly.

#ifndef AppVersion
  #error AppVersion must be defined: run scripts/build_windows.ps1
#endif
#ifndef OutputBaseName
  #error OutputBaseName must be defined: run scripts/build_windows.ps1
#endif

#define AppName "SardiPing"
#define AppExe "SardiPing.exe"

[Setup]
; Never change AppId: Windows uses it to recognise updates and the uninstaller.
AppId={{6CF2534F-AE91-4B01-86B8-D05B77311BB1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=AoHane
AppPublisherURL=https://github.com/AoHaneX/sardiping
AppSupportURL=https://github.com/AoHaneX/sardiping/issues
AppUpdatesURL=https://github.com/AoHaneX/sardiping/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\SardiPing
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Per user only: the uninstaller removes the user's Run value and data folder, which an all-users (administrator) installation
; would look for in the administrator's account.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
LicenseFile=..\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; SardiPing lives in the notification area: close it before updating or uninstalling.
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.RemoveUserData=Supprimer aussi l'historique, les mesures et les préférences de SardiPing ?%n%nChoisissez « Non » pour les conserver en vue d'une réinstallation.
english.RemoveUserData=Also remove the SardiPing history, measurements and preferences?%n%nChoose "No" to keep them for a later reinstallation.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove the runtime of a previous version so that no outdated library is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.SardiPing"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.SardiPing"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
// Same locations as sardiping.paths.data_dir() and sardiping.platform.autostart.
const
  DataFolder = '{localappdata}\BlueShrimp\SardiPing';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'SardiPing';

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Folder: String;
begin
  // The sign-in entry would point to a removed program: always remove it, first.
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValue);
  if CurUninstallStep <> usPostUninstall then
    Exit;
  // Personal data is kept unless the user explicitly asks otherwise; silent uninstalls always keep it.
  if UninstallSilent then
    Exit;
  if MsgBox(CustomMessage('RemoveUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;
  Folder := ExpandConstant(DataFolder);
  DelTree(Folder, True, True, True);
  RemoveDir(ExtractFileDir(Folder));
end;
