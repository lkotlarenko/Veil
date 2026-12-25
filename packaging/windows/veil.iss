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
AppComments=Your own gallery and media tools, in the browser
AppCopyright=© 2026 Elly (lkotlarenko) and Veil contributors
VersionInfoVersion={#Version}
VersionInfoCompany=Elly (lkotlarenko)
VersionInfoDescription=Setup of Veil
VersionInfoCopyright=© 2026 Elly (lkotlarenko) and Veil contributors. AGPL-3.0-or-later
VersionInfoProductName=Veil
VersionInfoProductVersion={#Version}
VersionInfoTextVersion={#Version}
VersionInfoProductTextVersion={#Version}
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
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "ptBR"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[CustomMessages]
en.DesktopIcon=Put an icon on the desktop
es.DesktopIcon=Poner un icono en el escritorio
ptBR.DesktopIcon=Colocar um ícone na área de trabalho
en.About=Your own gallery and media tools
es.About=Tu propia galería y tus herramientas multimedia
ptBR.About=A sua própria galeria e ferramentas de mídia
en.OpenVeil=Open Veil
es.OpenVeil=Abrir Veil
ptBR.OpenVeil=Abrir o Veil
en.KeepData=Do you want to keep your settings and saved items?%n%nChoose Yes if you may install Veil again. Choose No to delete them too.%nYour folders with pictures and videos are never touched.%n%nIf you want a backup first, choose Cancel. You find it in the settings of Veil.
es.KeepData=¿Quieres conservar tus ajustes y los elementos guardados?%n%nElige Sí si quizá vuelvas a instalar Veil. Elige No para borrarlos también.%nTus carpetas con imágenes y vídeos nunca se tocan.%n%nSi antes quieres una copia de seguridad, elige Cancelar. La encuentras en los ajustes de Veil.
ptBR.KeepData=Você quer manter as suas configurações e os itens salvos?%n%nEscolha Sim se talvez instale o Veil de novo. Escolha Não para apagá-los também.%nAs suas pastas com imagens e vídeos nunca são tocadas.%n%nSe quiser antes um backup, escolha Cancelar. Ele está nas configurações do Veil.

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"

[InstallDelete]
; The launcher and its Python are replaced as a whole. Versions stay, each in its own folder.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\versions\{#Version}"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Veil"; Filename: "{app}\Veil.exe"; Comment: "{cm:About}"
Name: "{userdesktop}\Veil"; Filename: "{app}\Veil.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Veil.exe"; Parameters: "--installed"; Description: "{cm:OpenVeil}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; What Veil itself puts next to its launcher: updates and which version to start.
Type: filesandordirs; Name: "{app}\versions"
Type: filesandordirs; Name: "{app}\snapshot"
Type: filesandordirs; Name: "{app}\.new-*"
Type: files; Name: "{app}\state.json"
Type: files; Name: "{app}\ready.json"
Type: files; Name: "{userstartup}\Veil.lnk"
Type: files; Name: "{userdesktop}\Veil.lnk"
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
    Answer := MsgBox(CustomMessage('KeepData'), mbConfirmation, MB_YESNOCANCEL);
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
