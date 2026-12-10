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
    "نور ${VERSION}$\r$\n$\r$\nسيُنزَّل النظام (نحو 6GB) إلى مجلد المستندات\Nour، ويُتحقق من سلامته،$\r$\nثم يُشغَّل في جهاز افتراضي عبر VirtualBox (يُعرض عليك تثبيته إن لم يكن موجودًا).$\r$\nالمطلوب: نحو 50GB مساحة فارغة، و16GB ذاكرة يُفضَّل.$\r$\n$\r$\nNour OS ${VERSION} will be downloaded (about 6 GB) to Documents\Nour, verified,$\r$\nand started in a VirtualBox virtual machine (you will be offered to install VirtualBox if needed).$\r$\nNeeds about 50 GB free disk space; 16 GB RAM recommended." \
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
  ExecWait '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\run-on-windows.ps1" -Pause $0' $1
  SetOutPath "$TEMP"
SectionEnd
