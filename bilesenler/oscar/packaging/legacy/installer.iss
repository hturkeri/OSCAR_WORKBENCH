[Setup]
AppId={code:InstallationId}
UsePreviousLanguage=no
AppName=FGM Studio
AppVersion=2.1.0
AppPublisher=FGM Studio
DefaultDirName={localappdata}\Programs\FGM Studio
DefaultGroupName=FGM Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=FGMStudio-2.1.0-Setup-x64
SetupIconFile=fgm.ico
UninstallDisplayIcon={app}\FGMStudio.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\dist\FGMStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\FGM Studio"; Filename: "{app}\FGMStudio.exe"; WorkingDir: "{app}"; Check: CreateUserIcons
Name: "{userdesktop}\FGM Studio"; Filename: "{app}\FGMStudio.exe"; WorkingDir: "{app}"; Check: CreateUserIcons

[Run]
Filename: "{app}\FGMStudio.exe"; Description: "FGM Studio"; Flags: nowait postinstall skipifsilent

[Code]
function CreateUserIcons: Boolean;
begin
  Result := (ExpandConstant('{param:TestInstall|0}') <> '1') and (not WizardNoIcons);
end;

function InstallationId(Param: String): String;
begin
  { Isolated installer verification must not replace a user's existing entry. }
  if ExpandConstant('{param:TestInstall|0}') = '1' then
    Result := '{2D76D143-5D42-45BF-991E-3C70DBB1B927}'
  else
    Result := '{A91A7F97-B847-4E2D-A8F4-8213749C96AD}';
end;
