[Setup]
AppId={{8AB802BE-1E92-4AF1-9D3E-39979E41732F}
AppName=OSCAR CFD
AppVersion=1.0.0
AppPublisher=OSCAR CFD
DefaultDirName={localappdata}\Programs\OSCAR CFD
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=OSCAR-CFD-v2106-Setup-x64
SetupIconFile=..\GUI\foamstudio\assets\oscar.ico
UninstallDisplayIcon={app}\FoamStudio.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\GUI\dist\FoamStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

Source: "..\openfoam\*"; DestDir: "{app}\runtime\windows"; Excludes: "sources\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\oscar-runtime-manifest.json"; DestDir: "{app}"; Flags: ignoreversion

Source: "..\runtime\python\*"; DestDir: "{app}\runtime\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\OSCAR-CFD-sources.zip"; DestDir: "{app}\sources"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\OSCAR CFD"; Filename: "{app}\FoamStudio.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\OSCAR CFD"; Filename: "{app}\FoamStudio.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\FoamStudio.exe"; Description: "OSCAR CFD"; Flags: nowait postinstall skipifsilent
