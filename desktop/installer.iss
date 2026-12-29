#ifndef AppVersion
  #define AppVersion "1.1.1"
#endif
#ifndef SourceDir
  #define SourceDir "dist\MultiAgentCollab"
#endif
#ifndef OutputDir
  #define OutputDir "..\release-assets"
#endif

[Setup]
AppId={{8F4C2E9A-7B1D-4C3A-9E6F-2B8D1A5C3E71}
AppName=多智能体自主协作开发平台
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
VersionInfoProductVersion={#AppVersion}.0
AppPublisher=FF-maker046
AppPublisherURL=https://github.com/FF-maker046/Multi-agent-collaboration
DefaultDirName={localappdata}\Programs\MultiAgentCollab
DefaultGroupName=多智能体自主协作开发平台
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=MultiAgentCollab-Setup-v{#AppVersion}-win64
SetupIconFile=app.ico
UninstallDisplayIcon={app}\MultiAgentCollab.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\多智能体自主协作开发平台"; Filename: "{app}\MultiAgentCollab.exe"; IconFilename: "{app}\MultiAgentCollab.exe"
Name: "{autodesktop}\多智能体自主协作开发平台"; Filename: "{app}\MultiAgentCollab.exe"; IconFilename: "{app}\MultiAgentCollab.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MultiAgentCollab.exe"; Description: "Launch 多智能体自主协作开发平台"; Flags: nowait postinstall skipifsilent
