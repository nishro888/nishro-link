; Nishro Link - the Windows setup wizard (Inno Setup 6).
;
;   Built by link\packaging\build-windows.ps1, which passes the version:
;   ISCC /DAppVersion=0.10.0 link\packaging\windows\NishroLink.iss
;
; One wizard, one permission prompt. It installs the program to Program Files,
; then has the program itself set up the service, the firewall and the
; settings (NishroLink.exe --install-service, see wininstall.py) - the same
; code that repairs an earlier install. It appears in Apps & features with its
; icon, version and publisher, and uninstalls cleanly from there.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6D3B5E2A-4C1F-4B8E-9E2D-5A7F1C3B8D40}
AppName=Nishro Link
AppVersion={#AppVersion}
AppVerName=Nishro Link {#AppVersion}
AppPublisher=nishro888
AppPublisherURL=https://github.com/nishro888/nishro-link
AppSupportURL=https://github.com/nishro888/nishro-link/issues
AppUpdatesURL=https://github.com/nishro888/nishro-link/releases
AppCopyright=Copyright (c) 2026 nishro888
VersionInfoVersion={#AppVersion}
; The same name and version, as text, as NishroLink.exe's: SignPath checks
; both before it signs (..\signpath\README.md).
VersionInfoTextVersion={#AppVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoProductName=Nishro Link
VersionInfoDescription=Nishro Link Setup
DefaultDirName={autopf}\Nishro Link
DisableProgramGroupPage=yes
LicenseFile=..\..\..\LICENSE
OutputDir=..\..\..\dist
OutputBaseFilename=NishroLink-Setup-{#AppVersion}
SetupIconFile=..\assets\nishro-link.ico
UninstallDisplayIcon={app}\NishroLink.exe
UninstallDisplayName=Nishro Link
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
UsedUserAreasWarning=no
MinVersion=10.0

[Messages]
WelcomeLabel2=This will install Nishro Link {#AppVersion} - one mouse and keyboard across your computers.%n%nIt runs in the background from the moment Windows starts, so another computer's mouse and keyboard also work on the lock and sign-in screens.%n%nIt also adds a Windows Firewall rule, so that your other computers can reach it on home and work networks - not on public ones.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; What an earlier version left beside the exe: replaced whole, never mixed.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; The program is a folder: NishroLink.exe and the files it runs from.
Source: "..\..\..\dist\NishroLink\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Who wrote what is inside, and under which licence (MPL 1.1 for Avro Phonetic).
Source: "..\..\..\LICENSE"; DestDir: "{app}\licenses"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\..\..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\..\..\licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Nishro Link"; Filename: "{app}\NishroLink.exe"; Comment: "One mouse and keyboard across your computers"
Name: "{autodesktop}\Nishro Link"; Filename: "{app}\NishroLink.exe"; Tasks: desktopicon
; The tray icon, for everyone, at sign-in (tray.py).
Name: "{commonstartup}\Nishro Link tray"; Filename: "{app}\NishroLink.exe"; Parameters: "--tray"; Comment: "Nishro Link's everyday controls in the notification area"

[Run]
Filename:"{app}\NishroLink.exe"; Description: "Open Nishro Link"; Flags: postinstall nowait skipifsilent runasoriginaluser

[Code]
function ServiceStopped(): Boolean;
// True once the service says it is stopped - or there is no such service (a
// first install). The STATE line of `sc query`, as wininstall.state reads it.
// An answer that cannot be read counts as stopped: then it is as before, the
// hard way at once.
var
  Output: TExecOutput;
  Code, I: Integer;
begin
  Result := True;
  if not ExecAndCaptureOutput(ExpandConstant('{sys}\sc.exe'), 'query NishroLink', '',
                              SW_HIDE, ewWaitUntilTerminated, Code, Output) then
    Exit;
  for I := 0 to GetArrayLength(Output.StdOut) - 1 do
    if Pos('STATE', Output.StdOut[I]) > 0 then
    begin
      Result := Pos('STOPPED', Output.StdOut[I]) > 0;
      Exit;
    end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code, I: Integer;
begin
  // The service and any open window hold NishroLink.exe: stop them so it can
  // be replaced. sc.exe only asks the service to stop, so the stop is waited
  // for - up to 10 s, as wininstall.py waits - before anything is closed the
  // hard way. Closed while still stopping, the service counted as crashed,
  // and Windows' recovery started it again 2 s later, in the middle of the
  // copy (seen on the laptop, 2026-12-24).
  Exec(ExpandConstant('{sys}\sc.exe'), 'stop NishroLink', '', SW_HIDE,
       ewWaitUntilTerminated, Code);
  for I := 1 to 20 do
  begin
    if ServiceStopped() then
      Break;
    Sleep(500);
  end;
  // A service stuck starting or stopping is closed the hard way, with that
  // recovery cleared first so that nothing starts it during the copy.
  // --install-service, after the copy, sets the service up anew, recovery
  // and all.
  if not ServiceStopped() then
    Exec(ExpandConstant('{sys}\sc.exe'), 'failure NishroLink reset= 0 actions= ""', '',
         SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM NishroLink.exe', '', SW_HIDE,
       ewWaitUntilTerminated, Code);
  Sleep(800);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  Args: String;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Starting Nishro Link in the background...';
    Args := '--install-service --from-config "' +
            ExpandConstant('{userappdata}\NishroLink\config.json') + '"';
    if not Exec(ExpandConstant('{app}\NishroLink.exe'), Args, '', SW_HIDE,
                ewWaitUntilTerminated, Code) or (Code <> 0) then
      // (No line may start with "#": the preprocessor would take it.)
      MsgBox('Nishro Link is installed, but its background service did not ' +
             'start.' + #13#10#13#10 + 'Details are in ' +
             ExpandConstant('{commonappdata}\NishroLink\install.log'),
             mbError, MB_OK);
    // The tray icon at once, for whoever installed - not only from their next
    // sign-in. Started here, after the service, not as a [Run] entry: those
    // run BEFORE this step, and installing the service stops every other
    // NishroLink.exe - the new tray included.
    ExecAsOriginalUser(ExpandConstant('{app}\NishroLink.exe'), '--tray', '',
                       SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Args: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    Args := '--uninstall-service';
    if not UninstallSilent then
      if MsgBox('Also remove your Nishro Link settings and pairing?',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        Args := Args + ' --purge';
    Exec(ExpandConstant('{app}\NishroLink.exe'), Args, '', SW_HIDE,
         ewWaitUntilTerminated, Code);
  end;
end;
