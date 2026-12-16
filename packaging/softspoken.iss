; Per-user installer (no admin rights). Built by scripts\build.ps1:
;   ISCC.exe /DAppVersion=0.1.0 /DSourceDir=dist\Softspoken /DOutputDir=dist packaging\softspoken.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Softspoken"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{5C7E2A7B-3D1E-4F49-9B5E-5D0F4C6A9E21}
AppName=Softspoken
AppVersion={#AppVersion}
AppVerName=Softspoken {#AppVersion}
AppPublisher=Usman Sajid
AppPublisherURL=https://github.com/UsmanSajid313/softspoken
AppSupportURL=https://github.com/UsmanSajid313/softspoken/issues
AppUpdatesURL=https://github.com/UsmanSajid313/softspoken/releases
DefaultDirName={localappdata}\Programs\Softspoken
DefaultGroupName=Softspoken
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=Softspoken-{#AppVersion}-Setup
SetupIconFile=..\assets\softspoken.ico
UninstallDisplayIcon={app}\Softspoken.exe
UninstallDisplayName=Softspoken
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Ask the running app to close before upgrading or uninstalling.
AppMutex=Local\Softspoken.SingleInstance

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Softspoken"; Filename: "{app}\Softspoken.exe"; Comment: "Offline push-to-talk dictation"
Name: "{autodesktop}\Softspoken"; Filename: "{app}\Softspoken.exe"; Tasks: desktopicon

[Registry]
; The app manages its own "Start with Windows" entry; make sure uninstall removes it.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Softspoken"; ValueType: none; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Softspoken.exe"; Description: "Start Softspoken now"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\Softspoken');
    if DirExists(DataDir) and not UninstallSilent then
      if MsgBox('Also delete the downloaded speech model and your settings?' #13#10 + DataDir,
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
