[Setup]
#define AppName "Dota2-Minify"
#include "version_info.iss"

AppName={#AppName}
AppVersion={#AppVersion}

; The interface follows the Windows display language, which is how most people end up
; with an installer in the language they already read the app in. English is first, so a
; system in a language we do not ship falls back to it instead of asking.
ShowLanguageDialog=auto

; "PrivilegesRequired=lowest" ensures the installer doesn't require admin rights
; and defaults to a user-writable folder (Local AppData).
PrivilegesRequired=lowest
; Upgrades reuse the folder of the previous installation (`UsePreviousAppDir`, which
; defaults to yes) so an update is applied in place instead of silently landing in a
; second, empty folder. `DisableDirPage=auto` then skips the directory page on upgrades.
DefaultDirName={localappdata}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\Minify.exe
Compression=lzma2
SolidCompression=yes
OutputDir=.
OutputBaseFilename=Minify-Setup-v{#AppVersion}
; Ensure the app is closed before installing/updating
CloseApplications=yes
AppMutex=MinifyMutex
; Suppress the Start Menu folder page, and the directory page on upgrades
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableFinishedPage=yes
DisableDirPage=auto
AllowNoIcons=yes

; Version Info (FFI) for the setup executable itself
VersionInfoVersion={#NumericVersion}
VersionInfoDescription={#AppName} Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#NumericVersion}
VersionInfoCopyright=Copyright (C) 2026 Egezenn; unofficial fork build by banan2114

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
; Shown only when the registry says this machine already has Minify.
en.AlreadyInstalledCaption=Minify is already installed
en.AlreadyInstalledDescription=Version %1 is installed in this folder. This setup contains version %2.
en.ActionUpdate=Update to %1
en.ActionReinstall=Reinstall
en.ActionUninstall=Uninstall Minify
en.ActionHelp=Update replaces the program files, reinstall removes them first and installs them again, uninstall runs the uninstaller and closes this setup. Your mods, settings and downloaded tools are kept in every case.
en.ConfirmUninstall=Start uninstalling Minify? The uninstaller asks whether to keep your mods and settings, and this setup closes.
en.UninstallerMissing=The uninstaller of the installed copy could not be found. Remove Minify through Settings, Apps.
en.UninstallerFailed=The uninstaller did not start. Remove Minify through Settings, Apps.

ru.AlreadyInstalledCaption=Minify уже установлен
ru.AlreadyInstalledDescription=В этой папке установлена версия %1. В установщике версия %2.
ru.ActionUpdate=Обновить до %1
ru.ActionReinstall=Переустановить
ru.ActionUninstall=Удалить Minify
ru.ActionHelp=Обновление заменяет файлы программы, переустановка сначала удаляет их и ставит заново, удаление запускает деинсталлятор и закрывает установщик. Моды, настройки и скачанные инструменты сохраняются в любом случае.
ru.ConfirmUninstall=Начать удаление Minify? Деинсталлятор спросит, сохранять ли моды и настройки, а этот установщик закроется.
ru.UninstallerMissing=Не удалось найти деинсталлятор установленной копии. Удалите Minify через «Параметры → Приложения».
ru.UninstallerFailed=Деинсталлятор не запустился. Удалите Minify через «Параметры → Приложения».

[InstallDelete]
; Only throw away leftovers of an interrupted patch run. Everything the user owns
; (mods/, config/, cache/, logs/, backup/, downloaded tools) is kept untouched.
Type: filesandordirs; Name: "{app}\vpk_build"
Type: filesandordirs; Name: "{app}\vpk_replace"
Type: filesandordirs; Name: "{app}\vpk_merge"
; A reinstall starts from clean program files, which is the only way to get rid of
; leftovers an older version wrote and this one no longer ships. The user's own
; folders (mods, config, cache, logs, backup, downloaded tools) are not on this list.
Type: files; Name: "{app}\Minify.exe"; Check: ReinstallChosen
Type: filesandordirs; Name: "{app}\_internal"; Check: ReinstallChosen
Type: filesandordirs; Name: "{app}\plugins"; Check: ReinstallChosen
Type: filesandordirs; Name: "{app}\themes"; Check: ReinstallChosen
Type: filesandordirs; Name: "{app}\ui"; Check: ReinstallChosen

[UninstallDelete]
; Scratch artifacts left by a patch run or by "Create debug zip". They are not user
; data, so they are removed unconditionally; everything the user owns is handled by
; DeleteUserData() in [Code].
Type: files; Name: "{app}\minify_debug_*.zip"
Type: filesandordirs; Name: "{app}\vpk_build"
Type: filesandordirs; Name: "{app}\vpk_replace"
Type: filesandordirs; Name: "{app}\vpk_merge"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startmenuicon"; Description: "Create a &Start Menu shortcut"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Files are upgraded over the previous installation: nothing else is removed, so user
; mods, settings and downloaded tools survive. `Random Tweaks/styling.css` is the one
; shipped file that users are supposed to edit, so it is excluded here and only
; installed when it does not exist yet (see the entry below).
Source: "dist\Minify\*"; DestDir: "{app}"; Excludes: "mods\Random Tweaks\styling.css"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\Minify\mods\Random Tweaks\styling.css"; DestDir: "{app}\mods\Random Tweaks"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
; Create a folder in the Start Menu and put the shortcut inside it if the task is selected
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\Minify.exe"; Tasks: startmenuicon
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Minify.exe"; Tasks: desktopicon

[Run]
; `skipifsilent`: an update started from inside the app is installed while the app is
; closed, and the batch file that runs the setup starts it again afterwards - letting the
; setup do it too would put two windows on the screen.
Filename: "{app}\Minify.exe"; Description: "{cm:LaunchProgram,Dota2-Minify}"; Flags: nowait postinstall skipifsilent

[Code]
const
  { Inno Setup stores the uninstall entry under AppId_is1, and AppId defaults to AppName,
    so this is the key every earlier build of Minify wrote. }
  PreviousInstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppName}_is1';

var
  KeptUserDataDir: String;

  PreviousVersion: String;
  PreviousDir: String;
  PreviousRoot: Integer;
  HasPreviousInstall: Boolean;
  ReinstallSelected: Boolean;
  UninstallRequested: Boolean;
  ActionPage: TWizardPage;
  ActionUpdate, ActionReinstall, ActionUninstall: TNewRadioButton;

{ Where the previous copy lives: the path in the registry, or the folder this setup
  would use anyway, which Inno Setup points at the previous installation. }
function PreviousInstallDir: String;
begin
  if PreviousDir <> '' then
    Result := PreviousDir
  else
    Result := ExpandConstant('{app}');
end;

{ An update is not something the user has to ask for: the only reason this setup shows a
  choice is that there is an installation to act on. }
function DetectPreviousInstall: Boolean;
var
  Version, Dir: String;
  Root: Integer;
begin
  Result := False;

  Root := HKCU;
  if not RegQueryStringValue(Root, PreviousInstallKey, 'DisplayVersion', Version) then
  begin
    { Installers that required admin rights wrote here instead. }
    Root := HKLM;
    if not RegQueryStringValue(Root, PreviousInstallKey, 'DisplayVersion', Version) then
      Exit;
  end;

  if not RegQueryStringValue(Root, PreviousInstallKey, 'Inno Setup: App Path', Dir) or (Dir = '') then
    Dir := ExpandConstant('{app}');

  { A registry entry whose files are gone is the ghost of a manual delete. There is
    nothing to update or uninstall, so the wizard behaves like a first install. }
  if not FileExists(AddBackslash(Dir) + 'Minify.exe') then
  begin
    Log('A previous install is registered in ' + Dir + ', but Minify.exe is gone; treating this as a first install.');
    Exit;
  end;

  PreviousVersion := Version;
  PreviousDir := Dir;
  PreviousRoot := Root;
  Result := True;
end;

{ Read by [InstallDelete]: only a reinstall wipes the program files first. }
function ReinstallChosen: Boolean;
begin
  Result := ReinstallSelected;
end;

{ The registry stores the uninstall command quoted. }
function Unquoted(const Value: String): String;
begin
  Result := Value;
  if (Length(Result) > 1) and (Result[1] = '"') and (Result[Length(Result)] = '"') then
    Result := Copy(Result, 2, Length(Result) - 2);
end;

procedure RunUninstaller;
var
  Uninstaller: String;
  ResultCode: Integer;
begin
  Uninstaller := '';
  if not RegQueryStringValue(PreviousRoot, PreviousInstallKey, 'UninstallString', Uninstaller) then
    Uninstaller := '';
  Uninstaller := Unquoted(Uninstaller);

  if (Uninstaller = '') or (not FileExists(Uninstaller)) then
    Uninstaller := AddBackslash(PreviousInstallDir) + 'unins000.exe';

  if not FileExists(Uninstaller) then
  begin
    MsgBox(CustomMessage('UninstallerMissing'), mbError, MB_OK);
    Exit;
  end;

  if not Exec(Uninstaller, '', '', SW_SHOW, ewNoWait, ResultCode) then
    MsgBox(CustomMessage('UninstallerFailed'), mbError, MB_OK);
end;

{ The first page of an update: what is installed, and what this setup should do about
  it. A first install never sees it. }
procedure CreateActionPage;
var
  Help: TNewStaticText;
begin
  { CustomMessage/FmtMessage rather than an expanded "cm:" constant: ExpandConstant
    re-parses everything it is given, so the version number read from the registry becomes
    part of the expression - and a value holding a brace makes Setup fail at startup with
    "Internal error: Unclosed constant", which is what a silent update then dies of. }
  ActionPage := CreateCustomPage(wpWelcome,
    CustomMessage('AlreadyInstalledCaption'),
    FmtMessage(CustomMessage('AlreadyInstalledDescription'), [PreviousVersion, '{#AppVersion}']));

  { A custom page has no subcaption of its own, so the explanation is a label on it. }
  Help := TNewStaticText.Create(ActionPage);
  Help.Parent := ActionPage.Surface;
  Help.Left := ScaleX(0);
  Help.Top := ScaleY(0);
  Help.Width := ActionPage.SurfaceWidth;
  Help.Height := ScaleY(62);
  Help.AutoSize := False;
  Help.WordWrap := True;
  Help.Caption := CustomMessage('ActionHelp');

  ActionUpdate := TNewRadioButton.Create(ActionPage);
  ActionUpdate.Parent := ActionPage.Surface;
  ActionUpdate.Left := ScaleX(0);
  ActionUpdate.Top := ScaleY(70);
  ActionUpdate.Width := ActionPage.SurfaceWidth;
  ActionUpdate.Caption := FmtMessage(CustomMessage('ActionUpdate'), ['{#AppVersion}']);
  ActionUpdate.Checked := True;

  ActionReinstall := TNewRadioButton.Create(ActionPage);
  ActionReinstall.Parent := ActionPage.Surface;
  ActionReinstall.Left := ScaleX(0);
  ActionReinstall.Top := ScaleY(98);
  ActionReinstall.Width := ActionPage.SurfaceWidth;
  ActionReinstall.Caption := CustomMessage('ActionReinstall');

  ActionUninstall := TNewRadioButton.Create(ActionPage);
  ActionUninstall.Parent := ActionPage.Surface;
  ActionUninstall.Left := ScaleX(0);
  ActionUninstall.Top := ScaleY(126);
  ActionUninstall.Width := ActionPage.SurfaceWidth;
  ActionUninstall.Caption := CustomMessage('ActionUninstall');
end;

procedure InitializeWizard;
begin
  { Here rather than in InitializeSetup: the folder this setup would use is only known
    once the wizard exists, and that folder is the fallback when the registry has no
    path recorded. }
  HasPreviousInstall := False;
  try
    HasPreviousInstall := DetectPreviousInstall;
    if HasPreviousInstall then
      CreateActionPage;
  except
    { The page is a convenience, an install is not. An exception in here used to end
      Setup before it wrote a single file - silently, since the app starts it with
      /SUPPRESSMSGBOXES - and the update that "did not work" was this. Without the page
      this setup does exactly what it would have done anyway: update in place. }
    Log('The update page could not be built, continuing as a plain update: ' + GetExceptionMessage);
    HasPreviousInstall := False;
    ReinstallSelected := False;
    UninstallRequested := False;
    ActionPage := nil;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (ActionPage <> nil) and (PageID = ActionPage.ID) then
  begin
    { Nobody is there to answer in a silent install, and the app updates itself that
      way: the default (update in place) is what it expects. }
    Result := WizardSilent;
    Exit;
  end;

  if UninstallRequested then
  begin
    { Uninstalling needs no folder and no shortcuts: this setup is only here to hand
      over to the uninstaller. }
    if (PageID = wpSelectDir) or (PageID = wpSelectTasks) or
       (PageID = wpSelectProgramGroup) or (PageID = wpReady) then
      Result := True;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (ActionPage = nil) or (CurPageID <> ActionPage.ID) then
    Exit;

  if ActionUninstall.Checked then
  begin
    if MsgBox(CustomMessage('ConfirmUninstall'), mbConfirmation,
              MB_YESNO or MB_DEFBUTTON2) = IDYES then
      UninstallRequested := True
    else
      Result := False;
    Exit;
  end;

  ReinstallSelected := ActionReinstall.Checked;
end;

function DirHasEntries(const Dir: String): Boolean;
var
  FindRec: TFindRec;
begin
  Result := False;
  if FindFirst(Dir + '\*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
          Result := True;
      until Result or not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

procedure DeleteUserData();
var
  Path: string;
begin
  Path := ExpandConstant('{app}\config');
  DelTree(Path, True, True, True);
  Path := ExpandConstant('{app}\cache');
  DelTree(Path, True, True, True);
  Path := ExpandConstant('{app}\logs');
  DelTree(Path, True, True, True);
  Path := ExpandConstant('{app}\backup');
  DelTree(Path, True, True, True);
  Path := ExpandConstant('{app}\mods');
  DelTree(Path, True, True, True);
  { Backups left behind by installers that used to move the mods folder away. }
  DelTree(ExpandConstant('{app}\mods_old_*'), False, True, True);
  Path := ExpandConstant('{app}\Source2Viewer-CLI.exe');
  DeleteFile(Path);
  Path := ExpandConstant('{app}\rg.exe');
  DeleteFile(Path);
  { Leftovers of an uninstall that was interrupted between parking and restoring. }
  DelTree(ExpandConstant('{app}\.minify_kept_*'), False, True, True);
end;

{ Setups of earlier versions recorded `config`, `mods`, `cache`, `logs` and `backup` in the
  uninstall log, and Inno Setup appends to that log instead of replacing it. Those records
  delete the folders at uninstall time no matter what this script declares, so on "keep my
  data" the folders are moved aside first and put back once the uninstaller is finished. }
function ParkUserData(): Boolean;
var
  Names: array[0..4] of String;
  Index, Failures: Integer;
  Source, Target: String;
  FindRec: TFindRec;
begin
  if KeptUserDataDir <> '' then
  begin
    Result := True;
    Exit;
  end;
  Result := True;
  Failures := 0;
  KeptUserDataDir := ExpandConstant('{app}\.minify_kept_') + GetDateTimeString('yyyymmdd_hhnnss', #0, #0);

  Names[0] := 'config';
  Names[1] := 'cache';
  Names[2] := 'logs';
  Names[3] := 'backup';
  Names[4] := 'mods';
  for Index := 0 to 4 do
  begin
    Source := ExpandConstant('{app}\') + Names[Index];
    if DirExists(Source) then
    begin
      if not DirExists(KeptUserDataDir) then
        ForceDirectories(KeptUserDataDir);
      Target := KeptUserDataDir + '\' + Names[Index];
      if not RenameFile(Source, Target) then
      begin
        Log('Could not park ' + Source);
        Failures := Failures + 1;
      end
      else
        Log('Parked ' + Source);
    end;
  end;

  { `mods_old_*` folders are still listed in that log as well. }
  if FindFirst(ExpandConstant('{app}\mods_old_*'), FindRec) then
  begin
    repeat
      if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and
         (FindRec.Name <> '.') and (FindRec.Name <> '..') then
      begin
        if not DirExists(KeptUserDataDir) then
          ForceDirectories(KeptUserDataDir);
        if not RenameFile(ExpandConstant('{app}\') + FindRec.Name, KeptUserDataDir + '\' + FindRec.Name) then
        begin
          Log('Could not park ' + FindRec.Name);
          Failures := Failures + 1;
        end;
      end;
    until not FindNext(FindRec);
    FindClose(FindRec);
  end;

  Result := Failures = 0;
end;

procedure RestoreUserData();
var
  Source: String;
  FindRec: TFindRec;
begin
  if KeptUserDataDir = '' then
    Exit;
  if not DirExists(KeptUserDataDir) then
    Exit;

  if FindFirst(KeptUserDataDir + '\*', FindRec) then
  begin
    repeat
      if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
      begin
        Source := ExpandConstant('{app}\') + FindRec.Name;
        if not RenameFile(KeptUserDataDir + '\' + FindRec.Name, Source) then
          Log('Could not restore ' + FindRec.Name);
      end;
    until not FindNext(FindRec);
    FindClose(FindRec);
  end;
  RemoveDir(KeptUserDataDir);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Answer: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    { Runtime data is not listed in [UninstallDelete] so that an update never touches it,
      and so the user gets a say here. Deleting stays the default, exactly like before.
      An unattended uninstall cannot ask, so it keeps the previous behaviour. }
    if UninstallSilent then
      DeleteUserData()
    else
    begin
      Answer := MsgBox(
        'Do you also want to remove your mods, settings, logs and downloaded tools?' + #13#10 +
        'Choose No to keep them for a future reinstall.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON1);
      if Answer = IDYES then
        DeleteUserData()
      else if not ParkUserData() then
      begin
        { The historical delete records would now remove data that is still in place, so
          the uninstall has to stop instead of quietly losing it. }
        RestoreUserData();
        MsgBox('Minify could not move your data out of the way, and uninstalling would delete it.' + #13#10 +
               'The uninstall was cancelled. Close everything that uses these files and try again.',
               mbError, MB_OK);
        Abort;
      end;
    end;
  end;
end;

{ Runs last, after the uninstaller has processed every recorded deletion. }
procedure DeinitializeUninstall();
begin
  RestoreUserData();
end;

{ Moves everything below SrcDir into DstDir that is not there yet, so an install can pick
  up parked data even when the folder itself was recreated by the install. Anything that
  already exists is left alone and stays in SrcDir for a manual merge. }
function MergeTree(const SrcDir, DstDir: String): Boolean;
var
  FindRec: TFindRec;
  Src, Dst: String;
begin
  Result := True;
  if not FindFirst(SrcDir + '\*', FindRec) then
    Exit;
  try
    repeat
      if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
      begin
        Src := SrcDir + '\' + FindRec.Name;
        Dst := DstDir + '\' + FindRec.Name;
        if DirExists(Src) and DirExists(Dst) then
        begin
          if not MergeTree(Src, Dst) then
            Result := False;
        end
        else if DirExists(Dst) or FileExists(Dst) then
        begin
          Log('Kept data conflicts with an installed file, leaving ' + Src);
          Result := False;
        end
        else if RenameFile(Src, Dst) then
          Log('Restored kept data: ' + Dst)
        else
        begin
          Log('Could not restore kept data: ' + Src);
          Result := False;
        end;
      end;
    until not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

{ Data parked by an uninstall that never got to restore it (interrupted, or the app was
  still running) is put back before the new files land. Existing files are never replaced,
  so a fresh default copy always wins over an older one. }
procedure RestoreParkedUserData();
var
  KeepDir: String;
  FindRec: TFindRec;
begin
  if not DirExists(ExpandConstant('{app}')) then
    Exit;
  if not FindFirst(ExpandConstant('{app}\.minify_kept_*'), FindRec) then
    Exit;
  try
    repeat
      if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and
         (FindRec.Name <> '.') and (FindRec.Name <> '..') then
      begin
        KeepDir := ExpandConstant('{app}\') + FindRec.Name;
        MergeTree(KeepDir, ExpandConstant('{app}'));
        if DirHasEntries(KeepDir) then
          Log('Kept ' + KeepDir + ' for a manual merge')
        else
          RemoveDir(KeepDir);
      end;
    until not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    { Abort cannot end Setup from a page handler, but it can from here, and this is the
      last moment before anything is written: nothing exists to clean up. }
    if UninstallRequested then
    begin
      RunUninstaller;
      Abort;
    end;
    RestoreParkedUserData();
  end;
end;
