; NourOS-Setup.exe: downloads Nour OS from GitHub, verifies it, and runs it in VirtualBox.
; Build:  makensis -DVERSION=0.5.0 -DOUTFILE=out/NourOS-Setup.exe packaging/windows/nour-setup.nsi
; Without -DTAG it installs (and later updates to) the latest release: running it again always brings
; the newest Nour. -DTAG=v0.5.0 pins one release instead.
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
Caption "Nour OS ${VERSION} Setup"
OutFile "${OUTFILE}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
BrandingText "Nour OS - developed by a.altarawneh"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "Nour OS"
VIAddVersionKey /LANG=1033 "FileDescription" "Nour OS setup for Windows (VirtualBox)"
VIAddVersionKey /LANG=1033 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "CompanyName" "a.altarawneh"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Nour OS (c) a.altarawneh"

DirText "Nour OS (about 6 GB) will be downloaded to this folder, verified, and started in a VirtualBox virtual machine. The virtual machine's disk (up to 40 GB) is kept in the same folder.$\r$\nIf VirtualBox is not installed, you will be asked to install it. 16 GB RAM recommended." \
  "Download and virtual machine folder" "Browse..."
Page directory
Page instfiles

Function .onInit
  ; Prefer drive D: when it exists, so the large files stay off the system drive.
  IfFileExists "D:\*.*" 0 +3
    StrCpy $INSTDIR "D:\Nour"
    Return
  StrCpy $INSTDIR "$DOCUMENTS\Nour"
FunctionEnd

Section
  AddSize 52428800   ; about 50 GB: ISO parts, joined ISO and the virtual disk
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
  DetailPrint "Downloading and starting Nour OS in $INSTDIR (see the PowerShell window)..."
  ; "\." keeps a root folder such as D:\ from escaping the closing quote.
  ExecWait '"$2" -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\run-on-windows.ps1" -Pause -Folder "$INSTDIR\." $0' $1
  DetailPrint "Finished (exit code $1)."
  SetOutPath "$TEMP"
SectionEnd
