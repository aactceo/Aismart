<#
  Nour OS: download the latest release from GitHub and run it in VirtualBox on Windows.

  Run in PowerShell (no administrator needed unless VirtualBox must be installed):
    powershell -ExecutionPolicy Bypass -File run-on-windows.ps1
  Options: -Tag v0.5.0  -Folder "D:\Nour"  -MemoryMB 8192  -Cpus 4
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
  Write-Host "`nError: $_" -ForegroundColor Red
  if ($Pause) { Read-Host "Press Enter to close" | Out-Null }
  exit 1
}
$Repo = "aactceo/Aismart"
function Say($msg) { Write-Host $msg -ForegroundColor Cyan }

# ---------------------------------------------------------------- requirements
$ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($ramGB -lt 12) { Say "Warning: $ramGB GB RAM; 16 GB recommended." ; $MemoryMB = [math]::Min($MemoryMB, 4096) }
# Not in OneDrive: it would upload the 6 GB download (and the virtual disk) while it is written.
function In-OneDrive($path) {
  foreach ($od in @($env:OneDrive, $env:OneDriveConsumer, $env:OneDriveCommercial)) {
    if ($od -and $path.StartsWith($od, [StringComparison]::OrdinalIgnoreCase)) { return $true }
  }
  return $path -match '\\OneDrive( - [^\\]+)?\\'
}
if (In-OneDrive ([IO.Path]::GetFullPath($Folder))) {
  if ($PSBoundParameters.ContainsKey('Folder')) {
    Say "Warning: $Folder is inside OneDrive, which will try to upload these large files. A folder such as D:\Nour is better."
  } else {
    $drive = Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Name -ne $env:SystemDrive.TrimEnd(':') -and $_.Free -gt 20GB -and (Test-Path "$($_.Name):\") } |
      Sort-Object Free -Descending | Select-Object -First 1
    $Folder = if ($drive) { "$($drive.Name):\Nour" } else { Join-Path $env:SystemDrive "Nour" }
    Say "Your Documents folder is in OneDrive; using $Folder instead."
  }
}
$Folder = [IO.Path]::GetFullPath($Folder)   # normalizes "D:\Nour\." from the EXE
New-Item -ItemType Directory -Force -Path $Folder | Out-Null
$Folder = (Resolve-Path $Folder).Path
Say "Folder: $Folder"
function Get-FreeGB { [math]::Round((Get-PSDrive ((Resolve-Path $Folder).Drive.Name)).Free / 1GB, 1) }

# Find VBoxManage.exe. Works from 32-bit and 64-bit PowerShell, and right after a fresh install.
function Find-VBoxManage {
  $dirs = @()
  foreach ($view in "Registry64", "Registry32") {
    try {
      $k = [Microsoft.Win32.RegistryKey]::OpenBaseKey("LocalMachine", $view).OpenSubKey("SOFTWARE\Oracle\VirtualBox")
      if ($k) { $dirs += $k.GetValue("InstallDir") }
    } catch {}
  }
  $dirs += [Environment]::GetEnvironmentVariable("VBOX_MSI_INSTALL_PATH", "Machine")
  $dirs += $env:VBOX_MSI_INSTALL_PATH
  foreach ($pf in $env:ProgramW6432, $env:ProgramFiles, "C:\Program Files") {
    if ($pf) { $dirs += (Join-Path $pf "Oracle\VirtualBox") }
  }
  foreach ($d in $dirs) {
    if ($d) { $f = Join-Path $d "VBoxManage.exe"; if (Test-Path $f) { return $f } }
  }
  $cmd = Get-Command VBoxManage.exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}
$VBox = Find-VBoxManage
if (-not $VBox) {
  Say "VirtualBox is not installed."
  $ans = Read-Host "Install it now with winget? (y/n)"
  if ($ans -notmatch '^(y|yes)$') { throw "VirtualBox is required" }
  winget install --id Oracle.VirtualBox -e --accept-source-agreements --accept-package-agreements
  $VBox = Find-VBoxManage
  if (-not $VBox) { throw "VirtualBox was installed but VBoxManage.exe was not found. Restart Windows and run this setup again." }
  Say "VirtualBox found: $VBox"
}

# ---------------------------------------------------------------- download
$api = if ($Tag) { "https://api.github.com/repos/$Repo/releases/tags/$Tag" } else { "https://api.github.com/repos/$Repo/releases/latest" }
$release = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "nour-installer" }
Say "Release: $($release.tag_name)"
$parts = $release.assets | Where-Object { $_.name -match '\.iso\.part\d+$' } | Sort-Object name
$sums = $release.assets | Where-Object { $_.name -eq "SHA256SUMS" }
if (-not $parts -or -not $sums) { throw "This release has no ISO parts" }
$isoName = ($parts[0].name -replace '\.part\d+$', '')

# ---------------------------------------------------------------- an earlier version
# A running Nour VM keeps the old ISO open and blocks attaching the new one: close it first.
$running = (& $VBox list runningvms) -match [regex]::Escape("`"$VmName`"")
if ($running) {
  Say "The virtual machine '$VmName' is running. It must be closed to update it."
  $ans = Read-Host "Close it now? Unsaved work inside it will be lost (y/n)"
  if ($ans -notmatch '^(y|yes)$') { throw "Close '$VmName' in VirtualBox, then run this setup again" }
  & $VBox controlvm $VmName acpipowerbutton | Out-Null
  for ($i = 0; $i -lt 30 -and ((& $VBox list runningvms) -match [regex]::Escape("`"$VmName`"")); $i++) { Start-Sleep 2 }
  if ((& $VBox list runningvms) -match [regex]::Escape("`"$VmName`"")) { & $VBox controlvm $VmName poweroff | Out-Null; Start-Sleep 3 }
  Say "'$VmName' is closed."
}
# Files of earlier versions (ISO parts and joined ISOs) are no longer needed: free their space.
$keep = @($parts.name) + $isoName
Get-ChildItem -LiteralPath $Folder -File | Where-Object {
  ($_.Name -match '^nour-os-.*\.iso(\.part\d+)?$') -and ($keep -notcontains $_.Name)
} | ForEach-Object {
  try { Remove-Item -LiteralPath $_.FullName -Force; Say "Removed the earlier version's file $($_.Name)" }
  catch { Say "Could not remove $($_.Name) (in use?); continuing" }
}

# Space: only what is still missing (parts not yet downloaded, the joined ISO, room for the VM disk).
$needBytes = 0
foreach ($p in $parts) { if (-not (Test-Path (Join-Path $Folder $p.name))) { $needBytes += $p.size } }
if (-not (Test-Path (Join-Path $Folder $isoName))) { $needBytes += ($parts | Measure-Object size -Sum).Sum }
$needGB = [math]::Ceiling($needBytes / 1GB) + 10
$freeGB = Get-FreeGB
if ($freeGB -lt $needGB) { throw "Need about $needGB GB free on the drive of $Folder (free: $freeGB GB). Free some space or choose another folder." }

# One part, resumed from where it stopped whenever the connection drops: a partial file is never thrown away.
function Get-Part($p) {
  for ($try = 1; $try -le 30; $try++) {
    if ((Test-Path $p.name) -and (Get-Item $p.name).Length -gt $p.size) { Remove-Item $p.name }
    if ((Test-Path $p.name) -and (Get-Item $p.name).Length -eq $p.size) { return }
    curl.exe -L --fail -C - --retry 5 --retry-all-errors --retry-delay 10 --speed-limit 1024 --speed-time 120 `
      -o $p.name $p.browser_download_url
    $code = $LASTEXITCODE
    if ($code -eq 0 -or ((Test-Path $p.name) -and (Get-Item $p.name).Length -eq $p.size)) { return }
    $have = if (Test-Path $p.name) { [math]::Round((Get-Item $p.name).Length / 1MB) } else { 0 }
    Say "Connection interrupted (curl $code) at $have of $([math]::Round($p.size / 1MB)) MB; resuming in 15 s (attempt $try of 30)..."
    Start-Sleep -Seconds 15
  }
  throw "Could not download $($p.name). Check the internet connection and run again: it continues where it stopped."
}

Push-Location $Folder
try {
  curl.exe -L --fail -s -o SHA256SUMS $sums.browser_download_url
  $expected = @{}
  foreach ($line in Get-Content SHA256SUMS) { $h, $n = $line -split '\s+\*?', 2; if ($n) { $expected[$n.Trim()] = $h.ToLower() } }

  foreach ($p in $parts) {
    $ok = (Test-Path $p.name) -and ((Get-FileHash $p.name -Algorithm SHA256).Hash.ToLower() -eq $expected[$p.name])
    if ($ok) { Say "Already downloaded: $($p.name)"; continue }
    Say "Downloading $($p.name) ($([math]::Round($p.size / 1MB)) MB)"
    Get-Part $p
    if ((Get-FileHash $p.name -Algorithm SHA256).Hash.ToLower() -ne $expected[$p.name]) {
      # Complete but damaged: only then is it downloaded again from the start.
      Remove-Item $p.name; Say "$($p.name) was damaged in transit; downloading it again"
      Get-Part $p
      if ((Get-FileHash $p.name -Algorithm SHA256).Hash.ToLower() -ne $expected[$p.name]) {
        Remove-Item $p.name; throw "Checksum mismatch for $($p.name); run again"
      }
    }
  }

  # ---------------------------------------------------------------- join and verify
  $iso = $isoName
  if (-not ((Test-Path $iso) -and ((Get-FileHash $iso -Algorithm SHA256).Hash.ToLower() -eq $expected[$iso]))) {
    Say "Joining parts into $iso"
    $out = [IO.File]::Create((Join-Path $Folder $iso))
    try { foreach ($p in $parts) { $in = [IO.File]::OpenRead((Join-Path $Folder $p.name)); $in.CopyTo($out); $in.Close() } }
    finally { $out.Close() }
    if ($expected.ContainsKey($iso) -and (Get-FileHash $iso -Algorithm SHA256).Hash.ToLower() -ne $expected[$iso]) {
      throw "The joined ISO does not match SHA256SUMS"
    }
  }
  Say "ISO verified: $iso"
  $isoPath = (Resolve-Path $iso).Path
} finally { Pop-Location }

# ---------------------------------------------------------------- virtual machine
$exists = (& $VBox list vms) -match [regex]::Escape("`"$VmName`"")
if (-not $exists) {
  # A VM removed from VirtualBox can leave its folder behind; VirtualBox then refuses
  # to create one with the same name. Keep the old files aside instead of deleting them.
  $leftover = Join-Path (Join-Path $Folder "VM") $VmName
  if (Test-Path $leftover) {
    $aside = "$leftover (old $(Get-Date -Format yyyyMMdd-HHmmss))"
    Say "Moving the files of an earlier '$VmName' aside: $aside"
    Move-Item -LiteralPath $leftover -Destination $aside
  }
  Say "Creating VM '$VmName'"
  & $VBox createvm --name $VmName --ostype Debian_64 --basefolder (Join-Path $Folder "VM") --register | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "VirtualBox could not create the VM '$VmName' (see the messages above)" }
  & $VBox modifyvm $VmName --memory $MemoryMB --cpus $Cpus --firmware efi --graphicscontroller vmsvga --vram 128 `
      --nic1 nat --mouse usbtablet --clipboard-mode bidirectional --ioapic on | Out-Null
  $vmDir = Split-Path ((& $VBox showvminfo $VmName --machinereadable | Select-String '^CfgFile=').ToString().Split('"')[1])
  $disk = Join-Path $vmDir "nour-disk.vdi"
  & $VBox createmedium disk --filename $disk --size ($DiskGB * 1024) --format VDI | Out-Null
  & $VBox storagectl $VmName --name SATA --add sata --controller IntelAhci --portcount 2 | Out-Null
  & $VBox storageattach $VmName --storagectl SATA --port 0 --device 0 --type hdd --medium $disk | Out-Null
  & $VBox storageattach $VmName --storagectl SATA --port 1 --device 0 --type dvddrive --medium $isoPath | Out-Null
} else {
  Say "VM exists; attaching the new ISO"
  & $VBox storageattach $VmName --storagectl SATA --port 1 --device 0 --type dvddrive --medium $isoPath | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "VirtualBox could not attach the new ISO to '$VmName' (see the messages above)" }
}
& $VBox startvm $VmName --type gui | Out-Null
if ($LASTEXITCODE -ne 0) { throw "VirtualBox could not start the VM '$VmName' (see the messages above)" }
Say "Nour OS is starting in VirtualBox. It runs live; choose 'Install Nour' on the desktop to install it to the virtual disk. Switch keyboard layout with Alt+Shift."
if ($Pause) { Read-Host "`nPress Enter to close" | Out-Null }
