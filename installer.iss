; Inno Setup script for SDM
#define F FileOpen(SourcePath + "\version.txt")
#define AppVer Trim(FileRead(F))
#expr FileClose(F)
; The extension ID from Edge Add-ons. While it is empty, Edge users add the extension by hand.
#ifndef EdgeId
#define EdgeId ""
#endif

[Setup]
AppName=Sajit Download Manager
AppVersion={#AppVer}
AppPublisher=Sajit Hasan
DefaultDirName={localappdata}\Programs\SDM
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
LicenseFile=LICENSE
SetupIconFile=logo.ico
UninstallDisplayIcon={app}\SDM.exe
OutputDir=Output
OutputBaseFilename=SDM-Setup
CloseApplications=yes
VersionInfoVersion={#AppVer}
VersionInfoProductName=Sajit Download Manager
VersionInfoProductTextVersion={#AppVer}
; GitHub Actions passes /DSignedBuild, so the uninstaller can be signed too
#ifdef SignedBuild
SignedUninstaller=yes
SignedUninstallerDir=uninst
#endif

[Tasks]
Name: desktopicon; Description: "Desktop icon"
Name: startup; Description: "Start SDM in the background when Windows starts (recommended)"

[Files]
Source: "dist\SDM\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "version.txt"; DestDir: "{app}"
Source: "repo.txt"; DestDir: "{app}"
Source: "icons\*"; DestDir: "{app}\icons"
Source: "logo.png"; DestDir: "{app}"
Source: "banner.png"; DestDir: "{app}"
Source: "LICENSE"; DestDir: "{app}"
Source: "BROWSER-SETUP.html"; DestDir: "{app}"
Source: "extension\*"; DestDir: "{app}\extension"; Flags: recursesubdirs ignoreversion
Source: "signed\sdm-firefox.xpi"; DestDir: "{app}"; Flags: skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\Sajit Download Manager"; Filename: "{app}\SDM.exe"
Name: "{autodesktop}\Sajit Download Manager"; Filename: "{app}\SDM.exe"; Tasks: desktopicon
Name: "{userstartup}\SDM"; Filename: "{app}\SDM.exe"; Parameters: "--minimized"; Tasks: startup

[Registry]
Root: HKCU; Subkey: "Software\Classes\sdm"; ValueType: string; ValueData: "URL:SDM"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\sdm"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\sdm\shell\open\command"; ValueType: string; ValueData: """{app}\SDM.exe"""
; SDM writes these itself (host.py), so that the browser can start it
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\io.github.sajit1076.sdm"; Flags: dontcreatekey uninsdeletekey
Root: HKCU; Subkey: "Software\Microsoft\Edge\NativeMessagingHosts\io.github.sajit1076.sdm"; Flags: dontcreatekey uninsdeletekey
Root: HKCU; Subkey: "Software\Chromium\NativeMessagingHosts\io.github.sajit1076.sdm"; Flags: dontcreatekey uninsdeletekey
Root: HKCU; Subkey: "Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\io.github.sajit1076.sdm"; Flags: dontcreatekey uninsdeletekey
Root: HKCU; Subkey: "Software\Mozilla\NativeMessagingHosts\io.github.sajit1076.sdm"; Flags: dontcreatekey uninsdeletekey
#if EdgeId != ""
; Edge gets the extension from its store and asks the user to turn it on
Root: HKCU; Subkey: "Software\Microsoft\Edge\Extensions\{#EdgeId}"; ValueType: string; ValueName: "update_url"; ValueData: "https://edge.microsoft.com/extensionwebstorebase/v1/crx"; Flags: uninsdeletekey
#endif

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM SDM.exe"; Flags: runhidden; RunOnceId: "StopSDM"

[Run]
Filename: "{app}\SDM.exe"; Flags: nowait; Check: WizardSilent
Filename: "{app}\SDM.exe"; Description: "Run SDM"; Flags: postinstall nowait skipifsilent
Filename: "{app}\BROWSER-SETUP.html"; Description: "How to enable the browser extension"; Flags: postinstall shellexec nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\history.json"
Type: files; Name: "{app}\settings.json"
Type: files; Name: "{app}\browser-host*.json"
Type: filesandordirs; Name: "{app}\tools"

[Code]
// SDM keeps running in the tray, so stop it before replacing its files
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SDM.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
