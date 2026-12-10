<#
  Nour OS: download the latest release from GitHub and run it in VirtualBox on Windows.
  نور: تنزيل آخر إصدار من GitHub وتشغيله في VirtualBox على ويندوز.

  Run in PowerShell (no administrator needed unless VirtualBox must be installed):
    powershell -ExecutionPolicy Bypass -File run-on-windows.ps1
  Options: -Tag v0.5.0  -Folder "$HOME\Documents\Nour"  -MemoryMB 8192  -Cpus 4
#>
param(
  [string]$Tag = "",
  [string]$Folder = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "Nour"),
  [int]$MemoryMB = 8192,
  [int]$Cpus = 4,
  [int]$DiskGB = 40,
  [string]$VmName = "Nour OS",
  [switch]$Pause   # keep the window open at the end (used by NourOS-Setup.exe)
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
trap {
  Write-Host "`nحدث خطأ / Error: $_" -ForegroundColor Red
  if ($Pause) { Read-Host "اضغط Enter للإغلاق / Press Enter to close" | Out-Null }
  exit 1
}
$Repo = "aactceo/Aismart"
function Say($ar, $en) { Write-Host "$ar`n  $en" -ForegroundColor Cyan }

# ---------------------------------------------------------------- requirements
$ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($ramGB -lt 12) { Say "تحذير: ذاكرة الجهاز $ramGB GB، والمطلوب 16GB لتشغيل مريح." "Warning: $ramGB GB RAM; 16 GB recommended." ; $MemoryMB = [math]::Min($MemoryMB, 4096) }
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
$freeGB = [math]::Round((Get-PSDrive ((Resolve-Path $Folder).Drive.Name)).Free / 1GB)
if ($freeGB -lt 50) { throw "Need about 50 GB free on the drive of $Folder (free: $freeGB GB) / تحتاج نحو 50GB مساحة فارغة" }

$VBox = Join-Path $env:ProgramFiles "Oracle\VirtualBox\VBoxManage.exe"
if (-not (Test-Path $VBox)) {
  Say "برنامج VirtualBox غير مثبت." "VirtualBox is not installed."
  $ans = Read-Host "Install it now with winget? / هل أثبّته الآن؟ (y/n)"
  if ($ans -notmatch '^(y|yes|ن|نعم)$') { throw "VirtualBox is required / VirtualBox مطلوب" }
  winget install --id Oracle.VirtualBox -e --accept-source-agreements --accept-package-agreements
  if (-not (Test-Path $VBox)) { throw "VirtualBox install did not finish; install it from virtualbox.org and run this again" }
}

# ---------------------------------------------------------------- download
$api = if ($Tag) { "https://api.github.com/repos/$Repo/releases/tags/$Tag" } else { "https://api.github.com/repos/$Repo/releases/latest" }
$release = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "nour-installer" }
Say "الإصدار: $($release.tag_name)" "Release: $($release.tag_name)"
$parts = $release.assets | Where-Object { $_.name -match '\.iso\.part\d+$' } | Sort-Object name
$sums = $release.assets | Where-Object { $_.name -eq "SHA256SUMS" }
if (-not $parts -or -not $sums) { throw "This release has no ISO parts / لا توجد أجزاء ISO في هذا الإصدار" }

Push-Location $Folder
try {
  curl.exe -L --fail -s -o SHA256SUMS $sums.browser_download_url
  $expected = @{}
  foreach ($line in Get-Content SHA256SUMS) { $h, $n = $line -split '\s+\*?', 2; if ($n) { $expected[$n.Trim()] = $h.ToLower() } }

  foreach ($p in $parts) {
    $ok = (Test-Path $p.name) -and ((Get-FileHash $p.name -Algorithm SHA256).Hash.ToLower() -eq $expected[$p.name])
    if ($ok) { Say "موجود ومتحقق منه: $($p.name)" "Already downloaded: $($p.name)"; continue }
    Say "تنزيل $($p.name) ($([math]::Round($p.size / 1MB)) MB)" "Downloading $($p.name)"
    curl.exe -L --fail -C - --retry 5 -o $p.name $p.browser_download_url
    if ((Get-FileHash $p.name -Algorithm SHA256).Hash.ToLower() -ne $expected[$p.name]) {
      Remove-Item $p.name; throw "Checksum mismatch for $($p.name); run again / بصمة الجزء غير مطابقة، أعد التشغيل"
    }
  }

  # ---------------------------------------------------------------- join and verify
  $iso = ($parts[0].name -replace '\.part\d+$', '')
  if (-not ((Test-Path $iso) -and ((Get-FileHash $iso -Algorithm SHA256).Hash.ToLower() -eq $expected[$iso]))) {
    Say "جمع الأجزاء في $iso" "Joining parts into $iso"
    $out = [IO.File]::Create((Join-Path $Folder $iso))
    try { foreach ($p in $parts) { $in = [IO.File]::OpenRead((Join-Path $Folder $p.name)); $in.CopyTo($out); $in.Close() } }
    finally { $out.Close() }
    if ($expected.ContainsKey($iso) -and (Get-FileHash $iso -Algorithm SHA256).Hash.ToLower() -ne $expected[$iso]) {
      throw "The joined ISO does not match SHA256SUMS / الملف المجمّع غير سليم"
    }
  }
  Say "ملف النظام سليم: $iso" "ISO verified: $iso"
  $isoPath = (Resolve-Path $iso).Path
} finally { Pop-Location }

# ---------------------------------------------------------------- virtual machine
$exists = (& $VBox list vms) -match [regex]::Escape("`"$VmName`"")
if (-not $exists) {
  Say "إنشاء الجهاز الافتراضي «$VmName»" "Creating VM '$VmName'"
  & $VBox createvm --name $VmName --ostype Debian_64 --register | Out-Null
  & $VBox modifyvm $VmName --memory $MemoryMB --cpus $Cpus --firmware efi --graphicscontroller vmsvga --vram 128 `
      --nic1 nat --mouse usbtablet --clipboard-mode bidirectional --ioapic on | Out-Null
  $vmDir = Split-Path ((& $VBox showvminfo $VmName --machinereadable | Select-String '^CfgFile=').ToString().Split('"')[1])
  $disk = Join-Path $vmDir "nour-disk.vdi"
  & $VBox createmedium disk --filename $disk --size ($DiskGB * 1024) --format VDI | Out-Null
  & $VBox storagectl $VmName --name SATA --add sata --controller IntelAhci --portcount 2 | Out-Null
  & $VBox storageattach $VmName --storagectl SATA --port 0 --device 0 --type hdd --medium $disk | Out-Null
  & $VBox storageattach $VmName --storagectl SATA --port 1 --device 0 --type dvddrive --medium $isoPath | Out-Null
} else {
  Say "الجهاز الافتراضي موجود؛ تحديث القرص الضوئي إلى الإصدار الجديد" "VM exists; attaching the new ISO"
  & $VBox storageattach $VmName --storagectl SATA --port 1 --device 0 --type dvddrive --medium $isoPath | Out-Null
}
& $VBox startvm $VmName --type gui | Out-Null
Say "تم تشغيل نور. يبدأ النظام مباشرة؛ ولتثبيته على القرص الافتراضي اختر «تثبيت نور» من سطح المكتب. التبديل بين لوحتي المفاتيح: Alt+Shift." `
    "Nour is starting. It runs live; choose 'Install Nour' on the desktop to install it to the virtual disk."
if ($Pause) { Read-Host "`nاضغط Enter للإغلاق / Press Enter to close" | Out-Null }
