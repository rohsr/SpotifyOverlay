Unicode true
Name "Spotify Overlay"
OutFile "${PAYLOAD}/SpotifyOverlay.exe"
Icon "${ROOT}/packaging/app.ico"
RequestExecutionLevel user
SilentInstall silent
AutoCloseWindow true
!include "FileFunc.nsh"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Spotify Overlay"
VIAddVersionKey "FileDescription" "Spotify Overlay desktop launcher"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Spotify Overlay contributors"
Section
  SetOutPath "$EXEDIR"
  ${GetParameters} $0
  ClearErrors
  Exec '"$EXEDIR\runtime\pythonw.exe" "$EXEDIR\run.pyw" $0'
  IfErrors 0 done
  MessageBox MB_ICONSTOP "Could not start Spotify Overlay. Please reinstall the application."
  done:
SectionEnd
