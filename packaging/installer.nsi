Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
Name "Spotify Overlay"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\SpotifyOverlay"
InstallDirRegKey HKCU "Software\SpotifyOverlay" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID zlib
ShowInstDetails show
ShowUninstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Spotify Overlay"
VIAddVersionKey "FileDescription" "Spotify Overlay Setup (Windows x64)"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Spotify Overlay contributors"
!define MUI_ICON "${ROOT}/packaging/app.ico"
!define MUI_UNICON "${ROOT}/packaging/app.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Install Spotify Overlay, a compact music controller for Windows 10 and 11 (64-bit).$\r$\n$\r$\nDesktop mode is ready to use. Fullscreen mode uses a separate RivaTuner Statistics Server installation."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\SpotifyOverlay.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Launch Spotify Overlay"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This build requires 64-bit Windows 10 or Windows 11."
    Abort
  ${EndIf}
  check_running:
  FindWindow $0 "" "Spotify Overlay"
  ${If} $0 != 0
    MessageBox MB_RETRYCANCEL "Quit Spotify Overlay from its tray menu before installing or updating." IDRETRY check_running
    Abort
  ${EndIf}
FunctionEnd

Section "Spotify Overlay" SEC_MAIN
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}/*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\SpotifyOverlay" "InstallDir" "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\Spotify Overlay"
  CreateShortcut "$SMPROGRAMS\Spotify Overlay\Spotify Overlay.lnk" "$INSTDIR\SpotifyOverlay.exe" "" "$INSTDIR\app.ico"
  CreateShortcut "$SMPROGRAMS\Spotify Overlay\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\Spotify Overlay.lnk" "$INSTDIR\SpotifyOverlay.exe" "" "$INSTDIR\app.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "DisplayName" "Spotify Overlay"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "DisplayIcon" "$INSTDIR\app.ico"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay" "NoRepair" 1
SectionEnd

Function un.onInit
  check_running:
  FindWindow $0 "" "Spotify Overlay"
  ${If} $0 != 0
    MessageBox MB_RETRYCANCEL "Quit Spotify Overlay from its tray menu before uninstalling." IDRETRY check_running
    Abort
  ${EndIf}
FunctionEnd

Section "Uninstall"
  SetShellVarContext current
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "SpotifyOverlay"
  Delete "$DESKTOP\Spotify Overlay.lnk"
  Delete "$SMPROGRAMS\Spotify Overlay\Spotify Overlay.lnk"
  Delete "$SMPROGRAMS\Spotify Overlay\Uninstall.lnk"
  RMDir "$SMPROGRAMS\Spotify Overlay"
  ; Remove only application-owned files; preserve saved themes and profiles in AppData.
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\spotify_overlay"
  Delete "$INSTDIR\SpotifyOverlay.exe"
  Delete "$INSTDIR\run.pyw"
  Delete "$INSTDIR\app.ico"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\preview.png"
  Delete "$INSTDIR\THIRD_PARTY_NOTICES.md"
  Delete "$INSTDIR\BUILD_MANIFEST.json"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\SpotifyOverlay"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotifyOverlay"
SectionEnd
