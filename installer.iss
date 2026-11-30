; NEO 윈도우 설치 파일 (Inno Setup) — 관리자 권한 없이 사용자 폴더에 설치
#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif
[Setup]
AppId={{BA135978-94D7-4CE6-AF3C-86A15FA38281}
AppName=NEO
AppVersion={#MyVersion}
AppPublisher=NEO
DefaultDirName={localappdata}\Programs\NEO
DefaultGroupName=NEO
PrivilegesRequired=lowest
OutputBaseFilename=NEO-Setup
SetupIconFile=dist\NEO\NEO.ico
UninstallDisplayIcon={app}\NEO.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "추가 작업:"

[Files]
Source: "dist\NEO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\NEO"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\neo_desktop.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\NEO.ico"
Name: "{autodesktop}\NEO"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\neo_desktop.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\NEO.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\neo_desktop.py"""; WorkingDir: "{app}\app"; Description: "NEO 실행"; Flags: nowait postinstall skipifsilent
