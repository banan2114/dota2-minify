[Setup]
#define AppName "Dota2-Minify"
#include "version_info.iss"

AppName={#AppName}
AppVersion={#AppVersion}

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
VersionInfoCopyright=Copyright (C) 2026 Egezenn

[InstallDelete]
; Only throw away leftovers of an interrupted patch run. Everything the user owns
; (mods/, config/, cache/, logs/, backup/, downloaded tools) is kept untouched.
Type: filesandordirs; Name: "{app}\vpk_build"
Type: filesandordirs; Name: "{app}\vpk_replace"
Type: filesandordirs; Name: "{app}\vpk_merge"

[UninstallDelete]
; Scratch artifacts left by a patch run or by "Create debug zip". They are not user
; data, so they are removed unconditionally; everything the user owns is handled by
; DeleteUserData() below and only after asking.
Type: files; Name: "{app}\minify_debug_*.zip"
Type: filesandordirs; Name: "{app}\vpk_build"
Type: filesandordirs; Name: "{app}\vpk_replace"
Type: filesandordirs; Name: "{app}\vpk_merge"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startmenuicon"; Description: "Create a &Start Menu shortcut"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Files are upgraded over the previous installation: nothing else is removed, so user
; mods, settings and downloaded tools survive. `User Styles/styling.css` is the one
; shipped file that users are supposed to edit, so it is excluded here and only
; installed when it does not exist yet (see the entry below).
Source: "dist\Minify\*"; DestDir: "{app}"; Excludes: "mods\User Styles\styling.css"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\Minify\mods\User Styles\styling.css"; DestDir: "{app}\mods\User Styles"; Flags: onlyifdoesntexist

[Icons]
; Create a folder in the Start Menu and put the shortcut inside it if the task is selected
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\Minify.exe"; Tasks: startmenuicon
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Minify.exe"; Tasks: desktopicon

[Run]
; Also runs in silent mode so an update started from inside the app restarts it afterwards.
Filename: "{app}\Minify.exe"; Description: "{cm:LaunchProgram,Dota2-Minify}"; Flags: nowait postinstall

[Code]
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
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Answer: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    { Runtime data is not removed by the uninstall log so that updates and repairs
      never wipe it. Ask before deleting it for good. }
    { Never block an unattended uninstall, and never delete user data silently. }
    if UninstallSilent then
      Exit;
    Answer := MsgBox(
      'Do you also want to remove your mods, settings, logs and downloaded tools?' + #13#10 +
      'Choose No to keep them for a future reinstall.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2);
    if Answer = IDYES then
      DeleteUserData();
  end;
end;
