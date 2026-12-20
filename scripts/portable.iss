[Setup]
#define AppName "Dota2-Minify Portable"
#include "version_info.iss"

AppName={#AppName}
AppVersion={#AppVersion}
PrivilegesRequired=lowest
; Updates must land in the SAME folder as the running copy, otherwise every release
; would create a new folder with an empty config/, mods/ and no downloaded tools.
DefaultDirName={code:GetPortableDir}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableFinishedPage=yes
Uninstallable=no
CreateUninstallRegKey=no
OutputDir=.
OutputBaseFilename=Minify-Portable-v{#AppVersion}
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
AppMutex=MinifyMutex

[InstallDelete]
; Only throw away leftovers of an interrupted patch run.
Type: filesandordirs; Name: "{app}\vpk_build"
Type: filesandordirs; Name: "{app}\vpk_replace"
Type: filesandordirs; Name: "{app}\vpk_merge"

[Files]
; Files are upgraded over the previous installation: nothing else is removed, so user
; mods, settings and downloaded tools survive. `Random Tweaks/styling.css` is the one
; shipped file that users are supposed to edit, so it is excluded here and only
; installed when it does not exist yet (see the entry below).
Source: "dist\Minify\*"; DestDir: "{app}"; Excludes: "mods\Random Tweaks\styling.css"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\Minify\mods\Random Tweaks\styling.css"; DestDir: "{app}\mods\Random Tweaks"; Flags: onlyifdoesntexist

[Run]
Filename: "{app}\Minify.exe"; Flags: nowait postinstall

[Code]
{ Picks the folder of an existing portable copy so an update upgrades it in place.
  Older releases used "Dota2-Minify-Portable-<version>" folders, which are reused as well. }
function GetPortableDir(Param: string): string;
var
  FindRec: TFindRec;
  Candidate: string;
  Found: Boolean;
begin
  Result := ExpandConstant('{src}\Dota2-Minify-Portable');
  if DirExists(Result) then
    Exit;

  Found := False;
  if FindFirst(ExpandConstant('{src}\Dota2-Minify-Portable-*'), FindRec) then
  begin
    try
      repeat
        Candidate := ExpandConstant('{src}\') + FindRec.Name;
        if DirExists(Candidate) then
        begin
          Result := Candidate;
          Found := True;
        end;
      until (Found) or (not FindNext(FindRec));
    finally
      FindClose(FindRec);
    end;
  end;
end;
