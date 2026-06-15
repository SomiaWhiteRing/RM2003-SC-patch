#define AppName "RPG Maker 2003(1.12a) Steam 简体中文化补丁"
#define AppVersion "0.3.0"
#define PayloadDir "..\build_sc_payload"

[Setup]
AppId={{52D2B7F5-A00D-4D52-8E3B-8B224D4771D5}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Community Patch Build
DefaultDirName={code:GetDefaultDir}
DisableProgramGroupPage=yes
DisableReadyMemo=no
DirExistsWarning=no
UsePreviousAppDir=no
OutputDir=..\dist
OutputBaseFilename=RPG Maker 2003(1.12a) Steam 简体中文化补丁
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x86 x64compatible
ArchitecturesInstallIn64BitMode=
Uninstallable=no
SetupLogging=yes

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Code]
var
  BackupDir: string;

function IsRpg2003Dir(const Dir: string): Boolean;
begin
  Result :=
    FileExists(AddBackslash(Dir) + 'rpg2003.exe') and
    FileExists(AddBackslash(Dir) + 'rpg_rt.exe.dat') and
    FileExists(AddBackslash(Dir) + 'setup.exe.dat');
end;

function GetDefaultDir(Param: string): string;
var
  Path: string;
begin
  if RegQueryStringValue(HKCU, 'SOFTWARE\KADOKAWA\rpg2003', 'ApplicationPath', Path) and IsRpg2003Dir(Path) then
    Result := Path
  else if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\KADOKAWA\rpg2003', 'ApplicationPath', Path) and IsRpg2003Dir(Path) then
    Result := Path
  else if RegQueryStringValue(HKLM, 'SOFTWARE\KADOKAWA\rpg2003', 'ApplicationPath', Path) and IsRpg2003Dir(Path) then
    Result := Path
  else
    Result := ExpandConstant('{pf32}\Steam\steamapps\common\RPG Maker 2003');
end;

function InitializeSetup(): Boolean;
begin
  if not WizardSilent then
    MsgBox(
      '本安装器会把 RPG Maker 2003(1.12a) Steam 英文版替换为简体中文补丁版。' + #13#10#13#10 +
      '请先在 Steam 中安装并至少运行一次 RPG Maker 2003。安装前建议用 Steam 校验/还原到英文原版。',
      mbInformation,
      MB_OK
    );
  Result := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectDir then begin
    if not IsRpg2003Dir(WizardDirValue) then begin
      MsgBox(
        '所选目录不是有效的 RPG Maker 2003 Steam 安装目录。' + #13#10 +
        '请选择包含 rpg2003.exe、rpg_rt.exe.dat、setup.exe.dat 的目录。',
        mbError,
        MB_OK
      );
      Result := False;
    end;
  end;
end;

procedure BackupOne(const RelPath: string);
var
  Src: string;
  Dst: string;
begin
  Src := ExpandConstant('{app}\') + RelPath;
  if FileExists(Src) then begin
    Dst := AddBackslash(BackupDir) + RelPath;
    ForceDirectories(ExtractFileDir(Dst));
    if FileExists(Dst) then
      Log('Backup kept: ' + Dst)
    else if not CopyFile(Src, Dst, False) then
      Log('Backup failed: ' + Src + ' -> ' + Dst);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then begin
    BackupDir := ExpandConstant('{app}\SC_Patch_Backup');
    ForceDirectories(BackupDir);
    BackupOne('rpg2003.exe');
    BackupOne('rpg_rt.exe.dat');
    BackupOne('rpg_rt.ldb.dat');
    BackupOne('setup.exe.dat');
    BackupOne('ultimate_eb.dll');
    BackupOne('ultimate_rt_eb.dll.dat');
    BackupOne('UNLHA32.DLL');
    BackupOne('Sample\ArcheiaPictureTutorial\RPG_RT.exe');
    BackupOne('Sample\ArcheiaPictureTutorial\RPG_RT.ldb');
    BackupOne('Sample\ArcheiaPictureTutorial\RPG_RT.lmt');
    BackupOne('Sample\ArcheiaPictureTutorial\ultimate_rt_eb.dll');
  end;
end;
