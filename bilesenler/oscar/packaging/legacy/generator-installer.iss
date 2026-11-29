[Setup]
AppId={code:InstallationId}
UsePreviousLanguage=no
AppName=FGM PDF Generator
AppVersion=4.3.0
AppPublisher=FGM PDF Generator
DefaultDirName={localappdata}\Programs\FGM PDF Generator
DefaultGroupName=FGM PDF Generator
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=FGMPDFGenerator-4.3.0-Setup-x64
SetupIconFile=fgm.ico
UninstallDisplayIcon={app}\FGMPDFGenerator.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\dist\FGMPDFGenerator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

#include "generator-obsolete.iss"

[Icons]
Name: "{userprograms}\FGM PDF Generator"; Filename: "{app}\FGMPDFGenerator.exe"; WorkingDir: "{app}"; Check: CreateUserIcons
Name: "{userdesktop}\FGM PDF Generator"; Filename: "{app}\FGMPDFGenerator.exe"; WorkingDir: "{app}"; Check: CreateUserIcons
Name: "{userprograms}\FGM PDF Generator - SK54 örnek dosyaları"; Filename: "{app}\_internal\examples\SK54"; Check: CreateUserIcons

[Run]
Filename: "{app}\FGMPDFGenerator.exe"; Description: "FGM PDF Generator"; Flags: nowait postinstall skipifsilent

[Code]
function CreateUserIcons: Boolean;
begin
  Result := (ExpandConstant('{param:TestInstall|0}') <> '1') and (not WizardNoIcons);
end;

function InstallationId(Param: String): String;
begin
  { Isolated installer verification must not replace a user's existing entry. }
  if ExpandConstant('{param:TestInstall|0}') = '1' then
    Result := '{99DA5F59-383D-439F-988D-C85FD1B5C0FD}'
  else
    Result := '{3ED6715B-E870-472B-8507-C4A61C96907E}';
end;
