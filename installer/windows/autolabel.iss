#ifndef RuntimeVariant
  #define RuntimeVariant "gpu"
#endif

#if RuntimeVariant == "cpu"
  #define MyAppName "AUTOLABEL Windows (CPU)"
  #define OutputBase "AUTOLABEL-Setup-Windows-CPU"
#else
  #define MyAppName "AUTOLABEL Windows (NVIDIA GPU)"
  #define OutputBase "AUTOLABEL-Setup-Windows-GPU"
#endif

#define MyAppVersion "0.1.1"
#define MyAppPublisher "AUTOLABEL"
#define MyAppExeName "autolabel.exe"
#define MyAppDir "AUTOLABEL"

[Setup]
AppId={{A7B3C4D5-E6F7-4890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppDir}
DefaultGroupName={#MyAppDir}
DisableProgramGroupPage=yes
OutputDir=..\..\release
OutputBaseFilename={#OutputBase}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=force
CloseApplicationsFilter=autolabel.exe;autolabel_backend.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\..\release\staging\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppDir}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Read me"; Filename: "{app}\CLIENT_README.txt"
Name: "{autodesktop}\{#MyAppDir}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall

[Code]
procedure StopAutolabelProcesses;
var
  ResultCode: Integer;
begin
  Exec('taskkill', '/IM autolabel.exe /F /T', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill', '/IM autolabel_backend.exe /F /T', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('powershell', '-NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure RemoveAutolabelAppData;
var
  AppDataDir: String;
begin
  AppDataDir := ExpandConstant('{localappdata}\AUTOLABEL');
  if DirExists(AppDataDir) then
    DelTree(AppDataDir, True, True, True);
end;

function InitializeSetup(): Boolean;
begin
  StopAutolabelProcesses;
  Result := True;
end;

function InitializeUninstall(): Boolean;
begin
  StopAutolabelProcesses;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopAutolabelProcesses;

  if CurUninstallStep = usPostUninstall then
  begin
    StopAutolabelProcesses;
    RemoveAutolabelAppData;
  end;
end;
