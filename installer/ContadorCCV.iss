; Instalador do Contador CCV (Inno Setup 6). Versão passada por /DAppVersion=x.y.z
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppId={{6E7C3A0B-5F1D-4C55-9B7E-CCV000000001}
AppName=Contador CCV
AppVersion={#AppVersion}
AppPublisher=Ecominas Meio Ambiente e Urbanismo
DefaultDirName={localappdata}\Programs\ContadorCCV
DefaultGroupName=Contador CCV
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ContadorCCV-setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
ChangesAssociations=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "..\dist\ContadorCCV\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Contador CCV"; Filename: "{app}\ContadorCCV.exe"
Name: "{userdesktop}\Contador CCV"; Filename: "{app}\ContadorCCV.exe"

[Registry]
; duplo clique em arquivos .ccv abre o programa
Root: HKCU; Subkey: "Software\Classes\.ccv"; ValueType: string; ValueData: "ContadorCCV.Sessao"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\ContadorCCV.Sessao"; ValueType: string; ValueData: "Contagem CCV"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\ContadorCCV.Sessao\shell\open\command"; ValueType: string; ValueData: """{app}\ContadorCCV.exe"" ""%1"""

[Run]
Filename: "{app}\ContadorCCV.exe"; Description: "Abrir o Contador CCV"; Flags: nowait postinstall skipifsilent
; atualização automática (instalação silenciosa): reabre o programa ao terminar
Filename: "{app}\ContadorCCV.exe"; Flags: nowait; Check: WizardSilent
