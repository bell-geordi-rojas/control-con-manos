; Instalador (Inno Setup 6). Lo ejecuta build.ps1, que define Dist.
[Setup]
AppId={{7C1E5B0A-3F4D-4E4B-9C55-2D6A8E1F9B30}
AppName=Control con Manos
AppVersion=1.0.0
DefaultDirName={autopf}\ControlConManos
DefaultGroupName=Control con Manos
; Instala solo para el usuario actual: no pide permisos de administrador
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=ControlConManos-Setup-1.0.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ControlConManos.exe

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Dist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Control con Manos"; Filename: "{app}\ControlConManos.exe"
Name: "{autodesktop}\Control con Manos"; Filename: "{app}\ControlConManos.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ControlConManos.exe"; Description: "{cm:LaunchProgram,Control con Manos}"; Flags: nowait postinstall skipifsilent
