; Graphica の Windows インストーラー(Inno Setup 6)。CI が PyInstaller の出力 dist\Graphica\ から作る。
;   iscc /DAppVersion=2.0.0 installer\graphica.iss
; 関連付けの名前(Graphica.Project と .gra / .graphica)は graphica/gui/file_association.py と同じにする。
; 環境設定のボタンで登録した人がインストーラーで入れ直しても、同じキーを上書きするだけで二重にならない。

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Graphica"
#define AppExe "Graphica.exe"
#define ProgId "Graphica.Project"

[Setup]
AppId={{6B0C2F4E-9A1D-4E7B-8C53-5F2D7E9A1B64}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=STsuruga
AppPublisherURL=https://github.com/STsuruga/Graphica
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; 管理者権限なしで入れられる(その利用者だけ)。管理者なら全員向けも選べる
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Graphica-{#AppVersion}-setup
SetupIconFile=..\graphica\Graphica.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
LicenseFile=..\dist\Graphica\LICENSE

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "fileassoc"; Description: ".gra と .graphica を {#AppName} で開く"; GroupDescription: "ファイルの関連付け:"

[Files]
Source: "..\dist\Graphica\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; HKA は、その利用者だけのインストールなら HKCU、全員向けなら HKLM
; ほかのソフトが、描く役(--render-worker)のある Graphica を見つけるための登録。関連付けと違って外せない。
; 場所と名前は docs/render_protocol/ の約束なので変えない。隣の Software\Graphica\Graphica は利用者の設定で、消さない
Root: HKA; Subkey: "Software\Graphica"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Graphica\Install"; ValueType: string; ValueName: "ExePath"; ValueData: "{app}\{#AppExe}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Graphica\Install"; ValueType: string; ValueName: "Version"; ValueData: "{#AppVersion}"
Root: HKA; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueName: ""; ValueData: "Graphica プロジェクト"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"",0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.gra"; ValueType: string; ValueName: ""; ValueData: "{#ProgId}"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.graphica"; ValueType: string; ValueName: ""; ValueData: "{#ProgId}"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.gra\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.graphica\OpenWithProgids"; ValueType: string; ValueName: "{#ProgId}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; アプリの中からの更新(gui/updater.py が /RELAUNCH=1 を付けて黙って実行する)では、入れ終わったら起動し直す。
; 管理者として入れ直したときも、元の利用者の権限で起動する
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: ShouldRelaunch

[Code]
// AI 連携の橋渡し(--ai-bridge)と描く役(--render-worker)は、ほかのソフトが起動したまま残り、窓が無いので
// /CLOSEAPPLICATIONS では閉じない。残っているとファイルを上書き・削除できない。ここに入っている exe のものだけを止める
procedure StopWindowlessProcesses;
var
  Exe, Command: String;
  ResultCode: Integer;
begin
  Exe := ExpandConstant('{app}\{#AppExe}');
  StringChangeEx(Exe, '''', '''''', True);
  Command := 'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq ''' + Exe + ''' -and ' +
    '$_.CommandLine -match ''--(ai-bridge|render-worker)'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -PassThru } | ' +
    'Wait-Process -Timeout 10';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -Command "' + Command + '"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopWindowlessProcesses;
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopWindowlessProcesses;
end;

function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
