; SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
; SPDX-License-Identifier: AGPL-3.0-or-later
; The installer for Windows. scripts/build_installer.py gives it Version, Source and Output.

#define Site "https://github.com/lkotlarenko/Veil"

[Setup]
AppId={{6E0C1B3C-6B0D-4E0B-9C55-2F1C6B4A7D10}
AppName=Veil
AppVersion={#Version}
AppVerName=Veil {#Version}
AppPublisher=Elly (lkotlarenko)
AppPublisherURL={#Site}
AppSupportURL={#Site}/issues
AppUpdatesURL={#Site}/releases
AppCopyright=© 2026 Elly (lkotlarenko) and Veil contributors
VersionInfoVersion={#Version}
VersionInfoCompany=Elly (lkotlarenko)
VersionInfoDescription=Setup of Veil
VersionInfoProductName=Veil
VersionInfoOriginalFileName=Veil-{#Version}-windows-x64-setup.exe
; Only for this person, so Windows never asks for an administrator.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Veil
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
LicenseFile={#Source}\versions\{#Version}\licences\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\Veil.exe
UninstallDisplayName=Veil
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir={#Output}
OutputBaseFilename=Veil-{#Version}-windows-x64-setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Put an icon on the desktop"

[InstallDelete]
; The launcher and its Python are replaced as a whole. Versions stay, each in its own folder.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\versions\{#Version}"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Veil"; Filename: "{app}\Veil.exe"; Comment: "Your own gallery and media tools"
Name: "{userdesktop}\Veil"; Filename: "{app}\Veil.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Veil.exe"; Parameters: "--installed"; Description: "Open Veil"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; What Veil itself puts next to its launcher: updates and which version to start.
Type: filesandordirs; Name: "{app}\versions"
Type: filesandordirs; Name: "{app}\snapshot"
Type: filesandordirs; Name: "{app}\.new-*"
Type: files; Name: "{app}\state.json"
Type: files; Name: "{app}\ready.json"
Type: files; Name: "{userstartup}\Veil.lnk"
Type: dirifempty; Name: "{app}"

[Code]
var
  DeleteData: Boolean;

{ Ask a running Veil to end, so that all of its files can be replaced or removed. }
procedure EndVeil();
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Veil.exe')) then
    Exec(ExpandConstant('{app}\Veil.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  EndVeil();
  Result := '';
end;

function HasOption(Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

function InitializeUninstall(): Boolean;
var
  Answer: Integer;
begin
  Result := True;
  if UninstallSilent then
    DeleteData := HasOption('/DELETEDATA')
  else
  begin
    Answer := MsgBox('Do you want to keep your settings and saved items?' + #13#10 + #13#10 +
      'Choose Yes if you may install Veil again. Choose No to delete them too.' + #13#10 +
      'Your folders with pictures and videos are never touched.', mbConfirmation, MB_YESNOCANCEL);
    DeleteData := Answer = IDNO;
    Result := Answer <> IDCANCEL;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code, I: Integer;
  Option: String;
begin
  if Step = usUninstall then
  begin
    EndVeil();
    if DeleteData then
      Option := '--forget-data'
    else
      Option := '--forget-programs';
    Exec(ExpandConstant('{app}\Veil.exe'), Option, '', SW_HIDE, ewWaitUntilTerminated, Code);
    { Windows keeps the files of a program until it has ended completely, so this may need a moment. }
    for I := 1 to 40 do
    begin
      if DelTree(ExpandConstant('{app}\versions'), True, True, True) then
        break;
      Sleep(500);
    end;
  end;
end;
