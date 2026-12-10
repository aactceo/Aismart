; NourOS-Setup.exe: downloads Nour OS from GitHub, verifies it, and runs it in VirtualBox.
; Build:  makensis -DVERSION=0.5.0 -DTAG=v0.5.0 -DOUTFILE=out/NourOS-Setup.exe packaging/windows/nour-setup.nsi
Unicode true
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!ifndef TAG
  !define TAG ""
!endif
!ifndef OUTFILE
  !define OUTFILE "NourOS-Setup.exe"
!endif

Name "Nour OS ${VERSION}"
OutFile "${OUTFILE}"
RequestExecutionLevel user
SilentInstall silent
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "Nour OS"
VIAddVersionKey /LANG=1033 "FileDescription" "Nour OS setup for Windows (VirtualBox)"
VIAddVersionKey /LANG=1033 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Nour OS project"

Section
  MessageBox MB_OKCANCEL|MB_ICONINFORMATION \
    "Nour OS ${VERSION}$\r$\n$\r$\nThis will download Nour OS (about 6 GB) to Documents\Nour, verify it,$\r$\nand start it in a VirtualBox virtual machine.$\r$\nIf VirtualBox is not installed, you will be asked to install it.$\r$\n$\r$\nRequirements: about 50 GB free disk space; 16 GB RAM recommended.$\r$\n$\r$\nClick OK to continue." \
    IDOK go
  Abort
go:
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "/oname=run-on-windows.ps1" "..\..\distro\preview\run-on-windows.ps1"
  StrCmp "${TAG}" "" 0 +3
    StrCpy $0 ""
    Goto +2
  StrCpy $0 '-Tag "${TAG}"'
  ; NSIS is 32-bit: use Sysnative to start the 64-bit PowerShell on 64-bit Windows.
  StrCpy $2 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$2" +2 0
    StrCpy $2 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  ExecWait '"$2" -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\run-on-windows.ps1" -Pause $0' $1
  SetOutPath "$TEMP"
SectionEnd
