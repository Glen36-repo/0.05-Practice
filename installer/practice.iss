; Inno Setup script for the 0.05 PRACTICE Windows installer. Run by installer/build.ps1.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{73DF0B47-299D-46CA-896D-7FFD6B51B34D}
AppName=0.05 PRACTICE
AppVersion={#AppVersion}
AppPublisher=0.05
DefaultDirName={autopf}\0.05 PRACTICE
DisableProgramGroupPage=yes
DefaultGroupName=0.05 PRACTICE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=0.05-PRACTICE-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\0.05 PRACTICE.exe
SetupIconFile=icon.ico
CloseApplications=yes
; lessons, progress and settings live in %LOCALAPPDATA%\0.05 PRACTICE. Upgrading or uninstalling leaves them alone.

[Tasks]
Name: "desktopicon"; Description: "Desktop shortcut"
Name: "claude"; Description: "Let Claude on this PC read your practice and write lessons"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\practice\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\0.05 PRACTICE"; Filename: "{app}\0.05 PRACTICE.exe"; WorkingDir: "{app}"
Name: "{group}\0.05 PRACTICE (pretend kit)"; Filename: "{app}\0.05 PRACTICE.exe"; Parameters: "--sim --port 8776"; WorkingDir: "{app}"
Name: "{group}\Uninstall 0.05 PRACTICE"; Filename: "{uninstallexe}"
Name: "{autodesktop}\0.05 PRACTICE"; Filename: "{app}\0.05 PRACTICE.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\practice.exe"; Parameters: "claude-setup"; Flags: runhidden runasoriginaluser; StatusMsg: "Adding it to Claude..."; Tasks: claude
Filename: "{app}\0.05 PRACTICE.exe"; Description: "Open 0.05 PRACTICE now"; Flags: postinstall nowait skipifsilent
; after an update from inside the app
Filename: "{app}\0.05 PRACTICE.exe"; Flags: nowait runasoriginaluser; Check: Updating

[UninstallRun]
Filename: "{app}\practice.exe"; Parameters: "claude-remove"; Flags: runhidden; RunOnceId: "claude"

[Code]
{ started by the app itself, see practice/update.py }
function Updating(): Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

function InitializeSetup(): Boolean;
begin
  { runs once Windows has had its Yes: tells the app it can close }
  if Updating() then
    CreateMutex('0.05PracticeUpdate');
  Result := True;
end;

{ Claude keeps copies of practice.exe running with "mcp". They have no window, so Windows can't ask them to close, and
  Setup can freeze trying. They hold nothing worth saving, so they're ended. The app itself is never ended here. }
procedure EndClaudesCopies();
var
  Found, One: Variant;
  I: Integer;
  Line, Path: String;
begin
  try
    Found := CreateOleObject('WbemScripting.SWbemLocator');
    Found := Found.ConnectServer('.', 'root\cimv2');
    Found := Found.ExecQuery('SELECT * FROM Win32_Process WHERE Name = "practice.exe"');
    for I := 0 to Found.Count - 1 do begin
      One := Found.ItemIndex(I);
      if VarIsNull(One.CommandLine) or VarIsNull(One.ExecutablePath) then
        continue;
      Line := One.CommandLine;
      Line := Trim(Line);
      Path := One.ExecutablePath;
      if (Copy(Line, Length(Line) - 3, 4) = ' mcp') and (CompareText(Path, ExpandConstant('{app}\practice.exe')) = 0) then begin
        Log('Ending a copy that Claude had running');
        One.Terminate();
        Sleep(500);  { its files are let go just after }
      end;
    end;
  except
    Log('Could not look for copies that Claude has running: ' + GetExceptionMessage);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    EndClaudesCopies();
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I: Integer;
begin
  EndClaudesCopies();
  Result := '';
  if not Updating() then
    exit;
  for I := 1 to 60 do begin
    if not CheckForMutexes('0.05PracticeClosing') then
      exit;
    Sleep(500);
  end;
  Result := '0.05 PRACTICE is still open. Close it and try again.';
end;
