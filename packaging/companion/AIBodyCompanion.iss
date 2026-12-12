; AIBody Companion installer (Inno Setup 6). Built by .github/workflows/companion-windows.yml:
;   ISCC /DAppVersion=<n> /DSourceDir=<PyInstaller onedir folder> /DOutputDir=<folder> AIBodyCompanion.iss
; Per-user install, no admin rights: %LOCALAPPDATA%\Programs\AIBody Companion. Settings of the launcher live in
; %LOCALAPPDATA%\AIBody Companion; the companion's config.json and log stay under <VaM>\Saves\PluginData\AIBody.
; VaM folder (Don, 21.11.2026 17:01): a wizard page "Your VaM folder" asks for it, prefilled by auto-detection
; (the folder chosen at the last setup, the launcher's remembered folder, common places on every drive) and accepts
; only a folder with VaM.exe. The choice is written to %LOCALAPPDATA%\AIBody Companion\launcher.json ("vam_root"),
; which the launcher reads first, so the companion never has to sit inside the VaM folder. Silent setup:
; /VAMDIR="D:\VaM" (must contain VaM.exe, else setup stops with an error); without it the detected folder is used,
; or none is written and the app asks once with its folder picker.
; Uninstall (version 43, Don 21.11.2026 20:05): also deletes our own packages <VaM>\AddonPackages\d0n.AIBody.<n>.var
; (exactly that name pattern, top level of AddonPackages only; nothing else in the VaM folder is touched). The VaM
; folder is the launcher's remembered one (launcher.json) or the one this setup recorded.
; Version 44 (Don 21.11.2026 20:39-21:02):
;  - the setup carries the package d0n.AIBody.<v>.var (/DVarFile=, built by tools/build_var.py in CI) and copies it to
;    <VaM>\AddonPackages (only when a folder with VaM.exe is known); the build fails without /DVarFile.
;  - at start it looks for an existing install (installed companion version, d0n.AIBody.<n>.var in AddonPackages) and
;    says so: same version = "already installed", OK reinstalls / repairs, Cancel stops; older = "Update from <old> to
;    <v>". Silent setups never ask (reinstall / update). Everything found is written to the setup log.
;  - every install deletes the other d0n.AIBody.<digits>.var at the top of AddonPackages (no option since Don 22:25),
;    only after the install succeeded and the new package is in place with the bundled SHA-256 (ssPostInstall,
;    Don 21:25). v44 deleted them at ssInstall, before copying: a failed / cancelled install left no package at all.
;  - a running AIBody Companion is ended with taskkill before the files are replaced (PrepareToInstall): its tray
;    windows refused Restart Manager's close request, so the v43 setup looped on "files in use".
;    CloseApplications=force stays as a fallback. SetupLogging=yes: %TEMP%\Setup Log <date> #<n>.txt for every run.
; Version 72 (Don 12.12.2026): the post-install cleanup also covers VaM's AddonPackagesUserPrefs folder.
;    Only at ssPostInstall and only after the new package is in place with the bundled SHA-256 (PlacePackage), the setup
;    removes (a) every other d0n.AIBody.<digits>.var in <VaM>\AddonPackages (as since v45) and (b) every other
;    d0n.AIBody.<digits>.prefs in <VaM>\AddonPackagesUserPrefs (VaM's per-package Always Allow / Deny files; stale ones
;    kept an old choice for versions that are gone). d0n.AIBody.<this version>.prefs stays; a missing AddonPackagesUserPrefs
;    folder is only logged (never created); a file that cannot be deleted is logged and skipped; the prefs step runs in
;    try / except so it cannot fail the setup; nothing else is touched, and the uninstaller still removes only
;    d0n.AIBody.<digits>.var. The legacy names d0n.AIBodySession / AIBodyPerson / AIBodyPerson2 are not handled.
; Version 73 (SOP-38): with the opt-in task grokbot\local selected, the Finished page starts Grok Bot BEFORE AIBody
;    Companion (the companion's config.json then uses the Grok Bot bridge, so Grok Bot should already run). [Run] entry
;    "Start Grok Bot now" sits right above "Launch AIBody Companion now"; post-install entries run in [Run] order, nowait
;    (the setup never waits for Grok Bot to exit). The exe is looked up read-only (FindGrokBotExe: the per-user uninstall
;    key of Grok Bot in HKCU, then the usual folders under %LOCALAPPDATA%\Programs); not found = logged and skipped, the
;    companion still starts. Without grokbot\local nothing of this runs and the [Run] entries behave exactly as in v72.
#ifndef AppVersion
  #define AppVersion "0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\AIBody Companion"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist\installer"
#endif
#ifndef VarFile
  #error VarFile is not defined: build the package with tools/build_var.py and pass /DVarFile=<path of d0n.AIBody.<v>.var>
#endif
#if !FileExists(VarFile)
  #error VarFile does not exist
#endif
#define VarName ExtractFileName(VarFile)
#ifndef VarSha256
  #define VarSha256 ""
#endif

[Setup]
AppId={{7522ADEB-3287-40BF-92C0-136F44CA092B}
AppName=AIBody Companion
AppVersion={#AppVersion}
AppVerName=AIBody Companion {#AppVersion}
AppPublisher=d0n
AppPublisherURL=https://github.com/d0n/vam_plugin
DefaultDirName={localappdata}\Programs\AIBody Companion
DefaultGroupName=AIBody Companion
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=AIBody Companion Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
SetupLogging=yes
RestartApplications=no
UninstallDisplayName=AIBody Companion
UninstallDisplayIcon={app}\AIBody Companion.exe

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "autostart"; Description: "Start with Windows"; Flags: unchecked
; Version 61: Grok Bot is OPT-IN (unchecked by default); the default install stays the direct method. local = download
; the Grok Bot desktop app from the official release feed, install it silently per user (/S) and switch AIBody to the
; Grok Bot bridge (config.json ai.driver = grok_bot, remote.enabled = true); cloud = install nothing more, keep the direct
; method (Grok's cloud through the xAI API). See companion/aibody_companion/grok_bot_setup.py, docs/GROK_BOT_BRIDGE.md.
; Version 71: "Install Grok Bot on this computer" has the unchecked flag as well (never pre-selected or recommended).
Name: "grokbot"; Description: "Grok Bot (optional): let Grok Bot drive the character through a local bridge"; GroupDescription: "Optional, off by default:"; Flags: unchecked
Name: "grokbot\local"; Description: "Install Grok Bot on this computer (download, about 200 MB) and use the Grok Bot bridge"; Flags: exclusive unchecked
Name: "grokbot\cloud"; Description: "Grok's cloud only: install nothing more, keep the direct method"; Flags: exclusive unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#VarFile}"; DestDir: "{code:AddonDir}"; Flags: ignoreversion; Check: HaveVamDir

[Icons]
Name: "{group}\AIBody Companion"; Filename: "{app}\AIBody Companion.exe"
Name: "{group}\Uninstall AIBody Companion"; Filename: "{uninstallexe}"
Name: "{userdesktop}\AIBody Companion"; Filename: "{app}\AIBody Companion.exe"; Tasks: desktopicon
Name: "{userstartup}\AIBody Companion"; Filename: "{app}\AIBody Companion.exe"; Tasks: autostart

[Run]
Filename: "{app}\AIBody Companion.exe"; Parameters: "--setup-grok-bot local --vam-root ""{code:VamDirArg}"""; StatusMsg: "Downloading and installing Grok Bot (optional) ..."; Tasks: grokbot\local; Check: HaveVamDir; Flags: waituntilterminated
Filename: "{app}\AIBody Companion.exe"; Parameters: "--setup-grok-bot cloud --vam-root ""{code:VamDirArg}"""; Tasks: grokbot\cloud; Check: HaveVamDir; Flags: waituntilterminated runhidden
Filename: "{code:GrokBotExe}"; Description: "Start Grok Bot now (before AIBody Companion)"; Tasks: grokbot\local; Check: GrokBotFound; AfterInstall: GrokBotStarted; Flags: nowait postinstall skipifsilent
Filename: "{app}\AIBody Companion.exe"; Description: "Launch AIBody Companion now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ""AIBody Companion.exe"""; Flags: runhidden; RunOnceId: "StopCompanion"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\AIBody Companion"

[Code]
const
  LauncherFolder = '{localappdata}\AIBody Companion';
  LauncherFile = 'launcher.json';

var
  VamPage: TInputDirWizardPage;
  VamDirParam: String;
  CompanionStillRunning: Boolean;
  GrokBotExePath: String;     { version 73: cache of FindGrokBotExe ('' = not looked up yet) }
  GrokBotLookedUp: Boolean;

function IsVamDir(const Dir: String): Boolean;
begin
  Result := (Trim(Dir) <> '') and FileExists(AddBackslash(Trim(Dir)) + 'VaM.exe');
end;

{ "vam_root" of the launcher's launcher.json, if there is one (JSON written by the launcher or by this setup). }
function LauncherVamDir(): String;
var
  Text: AnsiString;
  S: String;
  P: Integer;
begin
  Result := '';
  if not LoadStringFromFile(ExpandConstant(LauncherFolder) + '\' + LauncherFile, Text) then exit;
  S := String(Text);
  P := Pos('"vam_root"', S);
  if P = 0 then exit;
  S := Copy(S, P + Length('"vam_root"'), Length(S));
  P := Pos('"', S);
  if P = 0 then exit;
  S := Copy(S, P + 1, Length(S));
  P := Pos('"', S);
  if P = 0 then exit;
  S := Copy(S, 1, P - 1);
  if Pos('\u', S) > 0 then exit;   { non-ASCII escapes: let detection find it instead }
  StringChangeEx(S, '\\', '\', True);
  Result := S;
end;

function DetectVamDir(): String;
var
  Subs: array of String;
  D, I: Integer;
  Root, Home: String;
begin
  Result := GetPreviousData('VamDir', '');
  if IsVamDir(Result) then exit;
  Result := LauncherVamDir();
  if IsVamDir(Result) then exit;
  SetArrayLength(Subs, 7);
  Subs[0] := 'VaM'; Subs[1] := 'Virt-A-Mate'; Subs[2] := 'VAM'; Subs[3] := 'Games\VaM';
  Subs[4] := 'Games\Virt-A-Mate'; Subs[5] := 'Program Files\VaM'; Subs[6] := 'Program Files\Virt-A-Mate';
  for D := Ord('C') to Ord('Z') do
  begin
    Root := Chr(D) + ':\';
    if DirExists(Root) then
      for I := 0 to GetArrayLength(Subs) - 1 do
        if IsVamDir(Root + Subs[I]) then
        begin
          Result := Root + Subs[I];
          exit;
        end;
  end;
  Home := GetEnv('USERPROFILE');
  if Home <> '' then
  begin
    if IsVamDir(Home + '\VaM') then begin Result := Home + '\VaM'; exit; end;
    if IsVamDir(Home + '\Desktop\VaM') then begin Result := Home + '\Desktop\VaM'; exit; end;
    if IsVamDir(Home + '\Downloads\VaM') then begin Result := Home + '\Downloads\VaM'; exit; end;
    if IsVamDir(Home + '\Games\VaM') then begin Result := Home + '\Games\VaM'; exit; end;
  end;
  Result := '';
end;

{ Detection must never stop the setup: any error is logged and the field stays empty (the user browses). }
function SafeDetectVamDir(): String;
begin
  try
    Result := DetectVamDir();
  except
    Log('VaM folder detection failed: ' + GetExceptionMessage());
    Result := '';
  end;
end;

const
  ThisVersion = '{#AppVersion}';
  ThisVar = '{#VarName}';
  ThisPrefs = 'd0n.AIBody.{#AppVersion}.prefs';
  ThisVarSha256 = '{#VarSha256}';

{ The uninstall key Inno writes for this AppId (per user): DisplayVersion, the recorded VaM folder. }
function UninstKey(): String;
begin
  Result := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + ExpandConstant('{#SetupSetting("AppId")}') + '_is1';
end;

{ Version 43: our own package files only: "d0n.AIBody." + digits + ".var" (not d0n.AIBodySession.*, not other names). }
function IsOwnVar(const Name: String): Boolean;
var
  Middle: String;
  I: Integer;
begin
  Result := False;
  if (Length(Name) <= Length('d0n.AIBody.') + Length('.var')) then exit;
  if CompareText(Copy(Name, 1, Length('d0n.AIBody.')), 'd0n.AIBody.') <> 0 then exit;
  if CompareText(Copy(Name, Length(Name) - 3, 4), '.var') <> 0 then exit;
  Middle := Copy(Name, Length('d0n.AIBody.') + 1, Length(Name) - Length('d0n.AIBody.') - 4);
  if Middle = '' then exit;
  for I := 1 to Length(Middle) do
    if (Middle[I] < '0') or (Middle[I] > '9') then exit;
  Result := True;
end;

{ Version 72: Prefix + digits + Ext (e.g. 'd0n.AIBody.' '.prefs'), digits only in the middle. }
function IsNumberedName(const Name, Prefix, Ext: String): Boolean;
var
  Middle: String;
  I: Integer;
begin
  Result := False;
  if Length(Name) <= Length(Prefix) + Length(Ext) then exit;
  if CompareText(Copy(Name, 1, Length(Prefix)), Prefix) <> 0 then exit;
  if CompareText(Copy(Name, Length(Name) - Length(Ext) + 1, Length(Ext)), Ext) <> 0 then exit;
  Middle := Copy(Name, Length(Prefix) + 1, Length(Name) - Length(Prefix) - Length(Ext));
  if Middle = '' then exit;
  for I := 1 to Length(Middle) do
    if (Middle[I] < '0') or (Middle[I] > '9') then exit;
  Result := True;
end;

{ Version 72: file names directly in Folder (no sub folders) that are d0n.AIBody.<digits><Ext>. A missing folder gives
  an empty list. }
function ListOwn(const Folder, Ext: String): TArrayOfString;
var
  Rec: TFindRec;
  N: Integer;
begin
  N := 0;
  SetArrayLength(Result, 0);
  if not DirExists(Folder) then exit;
  if FindFirst(Folder + '\d0n.AIBody*' + Ext, Rec) then
  begin
    try
      repeat
        if ((Rec.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0) and
           IsNumberedName(Rec.Name, 'd0n.AIBody.', Ext) then
        begin
          SetArrayLength(Result, N + 1);
          Result[N] := Rec.Name;
          N := N + 1;
        end;
      until not FindNext(Rec);
    finally
      FindClose(Rec);
    end;
  end;
end;

{ The own packages directly in <VamDir>\AddonPackages (file names only). }
function OwnVars(const VamDir: String): TArrayOfString;
begin
  SetArrayLength(Result, 0);
  if Trim(VamDir) = '' then exit;
  Result := ListOwn(AddBackslash(Trim(VamDir)) + 'AddonPackages', '.var');
end;

function JoinNames(const Names: TArrayOfString): String;
var
  I: Integer;
begin
  Result := '';
  for I := 0 to GetArrayLength(Names) - 1 do
  begin
    if Result <> '' then Result := Result + ', ';
    Result := Result + Names[I];
  end;
  if Result = '' then Result := 'none';
end;

{ Deletes our own packages in <VamDir>\AddonPackages except the file named Keep ('' = all). Logs every name. }
procedure DeleteOwnVars(const VamDir, Keep: String);
var
  Folder: String;
  Names: TArrayOfString;
  I, N: Integer;
begin
  Folder := AddBackslash(Trim(VamDir)) + 'AddonPackages';
  Names := OwnVars(VamDir);
  N := 0;
  for I := 0 to GetArrayLength(Names) - 1 do
    if CompareText(Names[I], Keep) <> 0 then
    begin
      N := N + 1;
      if DeleteFile(Folder + '\' + Names[I]) then
        Log('Deleted ' + Folder + '\' + Names[I])
      else
        Log('Could not delete ' + Folder + '\' + Names[I] + ' (VaM still running?)');
    end;
  if N = 0 then Log('No other d0n.AIBody.<n>.var in ' + Folder);
end;

{ Version 72: deletes the files of ListOwn(Folder, Ext) except the one named Keep. Logs every name; a file that
  cannot be deleted is only logged. Returns the number deleted. }
function DeleteListed(const Folder, Ext, Keep: String): Integer;
var
  Names: TArrayOfString;
  I: Integer;
begin
  Result := 0;
  Names := ListOwn(Folder, Ext);
  for I := 0 to GetArrayLength(Names) - 1 do
    if CompareText(Names[I], Keep) <> 0 then
    begin
      if DeleteFile(Folder + '\' + Names[I]) then
      begin
        Log('Deleted ' + Folder + '\' + Names[I]);
        Result := Result + 1;
      end
      else
        Log('Could not delete ' + Folder + '\' + Names[I] + ' (VaM still running?)');
    end;
end;

{ Version 72: VaM's per-package Always Allow / Deny files <VamDir>\AddonPackagesUserPrefs\d0n.AIBody.<n>.prefs of every
  version except KeepPrefs. A missing folder is not an error (VaM creates it on first use). }
procedure DeleteOldPrefs(const VamDir, KeepPrefs: String);
var
  Folder: String;
  Found: TArrayOfString;
  N: Integer;
begin
  Folder := AddBackslash(Trim(VamDir)) + 'AddonPackagesUserPrefs';
  if not DirExists(Folder) then
  begin
    Log('Remove older AIBody prefs: ' + Folder + ' does not exist yet; nothing to remove');
    exit;
  end;
  Found := ListOwn(Folder, '.prefs');
  Log('Remove older AIBody prefs: found ' + JoinNames(Found) + ' in ' + Folder + '; keeping ' + KeepPrefs);
  N := DeleteListed(Folder, '.prefs', KeepPrefs);
  Log('Remove older AIBody prefs: ' + IntToStr(N) + ' deleted');
end;

{ The companion version this setup's AppId recorded (Inno writes DisplayVersion = AppVersion), '' = not installed. }
function InstalledVersion(): String;
begin
  if not RegQueryStringValue(HKCU, UninstKey(), 'DisplayVersion', Result) then Result := '';
  Result := Trim(Result);
end;

{ This version's package in AddonPackages: '' = not there, 'identical' (same SHA-256), 'different' (another build). }
function ThisVarState(const VamDir: String): String;
var
  Path, Sha: String;
begin
  Result := '';
  if Trim(VamDir) = '' then exit;
  Path := AddBackslash(Trim(VamDir)) + 'AddonPackages\' + ThisVar;
  if not FileExists(Path) then exit;
  Result := 'different';
  if ThisVarSha256 = '' then begin Result := 'present'; exit; end;
  try
    Sha := GetSHA256OfFile(Path);
  except
    Sha := '';
    Log('Could not read ' + Path + ': ' + GetExceptionMessage());
  end;
  if CompareText(Sha, ThisVarSha256) = 0 then Result := 'identical';
end;

{ Version 44 (Don 21:02): say what is already there. Same version: OK = reinstall / repair, Cancel = stop.
  Older (or newer) companion: "Update from <old> to <new>", OK continues. Silent setups never ask (they reinstall).
  22.11.2026 (Don): the text names no buttons any more - Windows shows them in its own language (OK / Abbrechen), so
  the English "OK: ... Cancel: ..." lines did not match them. }
function CheckExistingInstall(): Boolean;
var
  Dir, Old, VarState, Parts, Text: String;
  Found: TArrayOfString;
  Same: Boolean;
begin
  Result := True;
  if VamDirParam <> '' then Dir := VamDirParam else Dir := SafeDetectVamDir();
  Old := InstalledVersion();
  Found := OwnVars(Dir);
  VarState := ThisVarState(Dir);
  if Old = '' then Log('Existing install: AIBody Companion not installed') else Log('Existing install: AIBody Companion ' + Old);
  if Dir = '' then Log('Existing install: no VaM folder found yet')
  else Log('Existing install: AIBody packages in ' + AddBackslash(Dir) + 'AddonPackages: ' + JoinNames(Found)
           + '; ' + ThisVar + ': ' + VarState);
  Same := (Old = ThisVersion) or ((Old = '') and (VarState <> ''));
  if Same then
  begin
    Parts := '';
    if Old = ThisVersion then Parts := 'AIBody Companion ' + Old;
    if VarState <> '' then
    begin
      if Parts <> '' then Parts := Parts + ' and ';
      Parts := Parts + 'the package ' + ThisVar + ' in AddonPackages';
      if VarState = 'different' then Parts := Parts + ' (a different build)';
    end;
    Log('Existing install: same version ' + ThisVersion + ' (' + Parts + ')');
    Text := 'AIBody ' + ThisVersion + ' is already installed (' + Parts + ').' + #13#10#13#10 +
      'Reinstall / repair it? AIBody Companion is closed if it is running, its files and the package ' + ThisVar +
      ' are replaced.';
  end
  else if Old <> '' then
  begin
    if StrToIntDef(Old, 0) < StrToIntDef(ThisVersion, 0) then
      Text := 'Update from AIBody ' + Old + ' to ' + ThisVersion + '.'
    else
      Text := 'AIBody Companion ' + Old + ' is installed; this setup installs version ' + ThisVersion + ' over it.';
    Log('Existing install: ' + Text);
    Text := Text + #13#10#13#10 + 'AIBody Companion is closed if it is running and replaced, and the package ' + ThisVar +
      ' is copied to AddonPackages.';
    if VarState <> '' then Text := Text + ' (It is already there and will be replaced.)';
    if GetArrayLength(Found) > 0 then
      Text := Text + #13#10#13#10 + 'AIBody packages in AddonPackages now: ' + JoinNames(Found) + '. ' +
        'The older ones are removed once the new package is in place.';
  end
  else
  begin
    Log('Existing install: none (new install)');
    exit;
  end;
  if WizardSilent() then
  begin
    Log('Existing install: silent setup, continuing without asking (reinstall / update)');
    exit;
  end;
  if MsgBox(Text, mbConfirmation, MB_OKCANCEL) <> IDOK then
  begin
    Log('Existing install: the user chose Cancel; nothing was changed');
    Result := False;
  end
  else
    Log('Existing install: the user chose OK');
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  VamDirParam := Trim(ExpandConstant('{param:VAMDIR|}'));
  if (VamDirParam <> '') and not IsVamDir(VamDirParam) then
  begin
    Log('VAMDIR has no VaM.exe: ' + VamDirParam);
    SuppressibleMsgBox('The folder given with /VAMDIR has no VaM.exe:' + #13#10 + VamDirParam, mbError, MB_OK, IDOK);
    Result := False;
    exit;
  end;
  Result := CheckExistingInstall();
end;

procedure InitializeWizard();
var
  Found: String;
begin
  VamPage := CreateInputDirPage(wpSelectTasks, 'Your VaM folder',
    'Where is Virt-A-Mate installed?',
    'AIBody Companion works with the VaM folder you choose here: the folder that contains VaM.exe. ' +
    'It was looked for automatically; check it, or click Browse to choose another one. ' +
    'You can change it later by running this setup again.',
    False, '');
  VamPage.Add('VaM folder (the folder with VaM.exe):');
  if VamDirParam <> '' then Found := VamDirParam else Found := SafeDetectVamDir();
  { The page refuses an empty field ("You must enter a full path with drive letter"), which aborts a silent setup.
    Nothing found: suggest <system drive>\VaM; Next still accepts only a folder with VaM.exe, a silent setup then
    writes nothing (ChosenVamDir checks VaM.exe again) and the app asks with its folder picker. }
  if Found = '' then
  begin
    Found := ExpandConstant('{sd}') + '\VaM';
    VamPage.SubCaptionLabel.Caption := 'Your VaM folder was not found automatically. ' +
      'Click Browse and choose the folder that contains VaM.exe. ' +
      'You can change it later by running this setup again.';
    Log('VaM folder not found; suggested: ' + Found);
  end
  else
    Log('VaM folder prefilled: ' + Found);
  VamPage.Values[0] := Found;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  { Silent: no page check and never a message box (one hung the CI install); ChosenVamDir takes /VAMDIR or the
    detection, and CurStepChanged writes launcher.json only for a folder with VaM.exe. }
  if WizardSilent() then exit;
  if (VamPage <> nil) and (CurPageID = VamPage.ID) and not IsVamDir(VamPage.Values[0]) then
  begin
    SuppressibleMsgBox('There is no VaM.exe in this folder:' + #13#10 + VamPage.Values[0] + #13#10#13#10 +
      'Please choose the folder that contains VaM.exe (for example C:\VaM).', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function ChosenVamDir(): String;
begin
  if WizardSilent() then
  begin
    if VamDirParam <> '' then Result := VamDirParam else Result := SafeDetectVamDir();
  end
  else
    Result := Trim(VamPage.Values[0]);
  Result := RemoveBackslashUnlessRoot(Result);
end;

{ [Files]: the package goes to <VaM>\AddonPackages, only for a folder with VaM.exe. }
function AddonDir(Param: String): String;
begin
  Result := AddBackslash(ChosenVamDir()) + 'AddonPackages';
end;

{ Version 61: the VaM folder for the opt-in Grok Bot step (--setup-grok-bot ... --vam-root). }
function VamDirArg(Param: String): String;
begin
  Result := ChosenVamDir();
end;

{ Version 73: the Grok Bot desktop app's exe, '' = not found. Read-only: first the per-user uninstall entry whose
  DisplayName starts with "Grok Bot" (DisplayIcon, else InstallLocation + Grok Bot.exe), then the usual per-user folders
  under %LOCALAPPDATA%\Programs (the Grok Bot setup installs per user there, docs.x.ai/grok-bot/deployment). }
function ExeFromIcon(const Icon: String): String;
var
  S: String;
  P: Integer;
begin
  Result := '';
  S := Icon;
  StringChangeEx(S, '"', '', True);
  P := Pos('.exe', Lowercase(S));
  if P = 0 then exit;
  S := Copy(S, 1, P + 3);
  if (Pos('uninstall', Lowercase(ExtractFileName(S))) = 0) and FileExists(S) then Result := S;
end;

function FindGrokBotExe(): String;
var
  Keys: TArrayOfString;
  Root, DispName, Icon, Dir: String;
  I: Integer;
  Candidates: array of String;
begin
  Result := '';
  Root := 'Software\Microsoft\Windows\CurrentVersion\Uninstall';
  if RegGetSubkeyNames(HKCU, Root, Keys) then
    for I := 0 to GetArrayLength(Keys) - 1 do
      if RegQueryStringValue(HKCU, Root + '\' + Keys[I], 'DisplayName', DispName) and
         (Pos('grok bot', Lowercase(Trim(DispName))) = 1) then
      begin
        if RegQueryStringValue(HKCU, Root + '\' + Keys[I], 'DisplayIcon', Icon) then Result := ExeFromIcon(Icon);
        if (Result = '') and RegQueryStringValue(HKCU, Root + '\' + Keys[I], 'InstallLocation', Dir) and
           FileExists(AddBackslash(Trim(Dir)) + 'Grok Bot.exe') then
          Result := AddBackslash(Trim(Dir)) + 'Grok Bot.exe';
        if Result <> '' then
        begin
          Log('Grok Bot: found through the uninstall entry ' + Keys[I] + ': ' + Result);
          exit;
        end;
      end;
  SetArrayLength(Candidates, 3);
  Candidates[0] := ExpandConstant('{localappdata}') + '\Programs\Grok Bot\Grok Bot.exe';
  Candidates[1] := ExpandConstant('{localappdata}') + '\Programs\grok-bot\Grok Bot.exe';
  Candidates[2] := ExpandConstant('{localappdata}') + '\Programs\GrokBot\Grok Bot.exe';
  for I := 0 to GetArrayLength(Candidates) - 1 do
    if FileExists(Candidates[I]) then
    begin
      Result := Candidates[I];
      Log('Grok Bot: found ' + Result);
      exit;
    end;
end;

{ Version 73: [Run] Check of "Start Grok Bot now" (only reached with grokbot\local). Never raises. }
function GrokBotFound(): Boolean;
begin
  if not GrokBotLookedUp then
  begin
    GrokBotLookedUp := True;
    try
      GrokBotExePath := FindGrokBotExe();
    except
      Log('Grok Bot: lookup failed: ' + GetExceptionMessage());
      GrokBotExePath := '';
    end;
    if GrokBotExePath = '' then
      Log('Grok Bot: not found (no uninstall entry, nothing under ' + ExpandConstant('{localappdata}') +
          '\Programs); it is not started, AIBody Companion starts as usual. See grok_bot_setup.log.');
  end;
  Result := GrokBotExePath <> '';
end;

{ Version 73: [Run] Filename of "Start Grok Bot now". }
function GrokBotExe(Param: String): String;
begin
  if GrokBotFound() then Result := GrokBotExePath else Result := '';
end;

{ Version 73: runs right after Grok Bot was started (nowait), before the companion entry: a short head start. }
procedure GrokBotStarted();
begin
  Log('Grok Bot: started ' + GrokBotExePath + ' (not waiting for it to exit); AIBody Companion starts next');
  Sleep(2000);
end;

function HaveVamDir(): Boolean;
begin
  Result := IsVamDir(ChosenVamDir());
  if Result then Log('Package: copying ' + ThisVar + ' to ' + AddonDir(''))
  else Log('Package: no VaM folder known, ' + ThisVar + ' is not copied (put it into <VaM>\AddonPackages yourself)');
end;

function JsonEscape(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '\', '\\', True);
  StringChangeEx(Result, '"', '\"', True);
end;

procedure WriteLauncherSettings(const Dir: String);
var
  Lines: TArrayOfString;
  Folder: String;
begin
  Folder := ExpandConstant(LauncherFolder);
  ForceDirectories(Folder);
  SetArrayLength(Lines, 4);
  Lines[0] := '{';
  Lines[1] := '  "vam_root": "' + JsonEscape(Dir) + '",';
  Lines[2] := '  "vam_root_set_by": "setup"';
  Lines[3] := '}';
  if SaveStringsToUTF8File(Folder + '\' + LauncherFile, Lines, False) then
    Log('VaM folder written to ' + Folder + '\' + LauncherFile + ': ' + Dir)
  else
    Log('Could not write ' + Folder + '\' + LauncherFile);
end;

{ Version 45: the new package must be in place (and identical to the bundled one) before older ones are deleted. }
function PackageInPlace(const Path: String): Boolean;
var
  Sha: String;
begin
  Result := FileExists(Path);
  if not Result or (ThisVarSha256 = '') then exit;
  try
    Sha := GetSHA256OfFile(Path);
  except
    Sha := '';
  end;
  Result := CompareText(Sha, ThisVarSha256) = 0;
end;

{ Version 45: runs at ssPostInstall, i.e. only after every file (the companion and the package) was copied and the
  setup can no longer roll back. v44 deleted the older packages at ssInstall, before copying: when the copy then failed
  or was cancelled, the rollback removed the new package and the user had none (Don 21:25). }
procedure PlacePackage(const Dir: String);
var
  NewVar: String;
begin
  NewVar := AddonDir('') + '\' + ThisVar;
  if not PackageInPlace(NewVar) then
  begin
    Log('Package: ERROR ' + NewVar + ' is missing or not the bundled file after the install; older AIBody packages kept: ' +
        JoinNames(OwnVars(Dir)));
    if not WizardSilent() then
      MsgBox('The package ' + ThisVar + ' could not be placed in ' + AddonDir('') + '. Older AIBody packages were kept. ' +
        'Download ' + ThisVar + ' from the release page and copy it there yourself.', mbError, MB_OK);
    exit;
  end;
  Log('Package: ' + NewVar + ' in place (SHA-256 checked)');
  Log('Remove older AIBody packages: found ' + JoinNames(OwnVars(Dir)) + '; keeping ' + ThisVar);
  DeleteOwnVars(Dir, ThisVar);
  { Version 72: the prefs cleanup must never fail the setup (the new package is already in place). }
  try
    DeleteOldPrefs(Dir, ThisPrefs);
  except
    Log('Remove older AIBody prefs: ' + GetExceptionMessage());
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Dir: String;
begin
  if CurStep <> ssPostInstall then exit;
  Dir := ChosenVamDir();
  if IsVamDir(Dir) then
  begin
    PlacePackage(Dir);
    WriteLauncherSettings(Dir);
  end
  else
    Log('No VaM folder chosen or found; AIBody Companion asks with its folder picker on its first start.');
end;

{ Version 61: what a setup cannot do for Grok Bot (sign-in, local execution) is said on the last page. }
procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and WizardIsTaskSelected('grokbot\local') then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 +
      'Grok Bot (optional): open Grok Bot, sign in with your Cursor account and allow local execution on this ' +
      'computer (Settings > Computer). Back to the direct method at any time: config.json ai.driver "direct". ' +
      'Result of the Grok Bot step: <VaM>\Saves\PluginData\AIBody\logs\grok_bot_setup.log.';
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'VamDir', ChosenVamDir());
end;

{ Version 44: AIBody Companion's tray windows refuse Restart Manager's close request (v43 looped on "files in use"),
  so end it here, before any file is replaced. taskkill exit code 128 = no such process (left). }
procedure StopCompanion();
var
  Code, I: Integer;
begin
  for I := 1 to 20 do
  begin
    if not Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "AIBody Companion.exe"', '', SW_HIDE,
                ewWaitUntilTerminated, Code) then
    begin
      Log('Stop AIBody Companion: taskkill could not be started');
      exit;
    end;
    Log('Stop AIBody Companion: taskkill /F /IM "AIBody Companion.exe" exit code ' + IntToStr(Code));
    if Code = 128 then
    begin
      if I > 1 then Sleep(500);   { let Windows release the files of the ended process }
      exit;
    end;
    Sleep(250);
  end;
  CompanionStillRunning := True;
  Log('Stop AIBody Companion: still running after 20 tries (started as administrator?); setup stops before changing anything');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  CompanionStillRunning := False;
  StopCompanion();
  { Version 45: stop here (nothing changed yet) instead of failing halfway through the file copy. }
  if CompanionStillRunning then
    Result := 'AIBody Companion is still running and could not be closed (was it started as administrator?). ' +
      'Quit it from its tray icon or in Task Manager, then run this setup again. Nothing was changed.';
end;

{ Uninstall: the VaM folder from launcher.json (removed later by [UninstallDelete]) or the one the setup recorded. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dir: String;
begin
  if CurUninstallStep <> usUninstall then exit;
  Dir := LauncherVamDir();
  if not IsVamDir(Dir) then
    if not RegQueryStringValue(HKCU, UninstKey(), 'Inno Setup CodeFile: VamDir', Dir) then Dir := '';
  if IsVamDir(Dir) then
    DeleteOwnVars(Dir, '')
  else
    Log('Uninstall: no VaM folder known; no AIBody package deleted.');
end;
