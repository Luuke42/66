<#
.SYNOPSIS
    Sideloads Order 66 Quest 3 Standalone APK onto a connected Meta Quest 3 via ADB.
#>
param(
    [string]$RepoRoot = "C:\Users\roese\Documents\Modding\order66",
    [string]$ApkDir = "C:\Users\roese\AppData\Local\Order66_Build"
)

$ErrorActionPreference = "Stop"
$ver = (Get-Content -Raw (Join-Path $RepoRoot "VERSION")).Trim()
$apkPath = Join-Path $ApkDir "Order66_Quest3_v$ver.apk"
$adb = Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe"

if (-not (Test-Path $apkPath)) {
    throw "Quest 3 APK not found: $apkPath. Run build_quest3_apk.ps1 first."
}
if (-not (Test-Path $adb)) {
    throw "adb.exe not found at $adb. Run setup_quest3_toolchain.ps1 first."
}

$devicesOut = & $adb devices
Write-Host ($devicesOut -join "`n")
$connected = $devicesOut | Where-Object { $_ -match "\tdevice$" }
if (-not $connected) {
    Write-Host ""
    Write-Host "No Meta Quest 3 headset detected over USB/ADB."
    Write-Host "To sideload:"
    Write-Host "  1. Enable Developer Mode in the Meta Horizon app."
    Write-Host "  2. Connect Quest 3 via USB-C and accept the USB Debugging prompt in-headset."
    Write-Host "  3. Re-run: powershell -ExecutionPolicy Bypass -File tools\release\install_quest3.ps1"
    exit 0
}

Write-Host "Installing $apkPath onto Meta Quest 3..."
& $adb install -r $apkPath
if ($LASTEXITCODE -ne 0) { throw "adb install failed (exit $LASTEXITCODE)" }
Write-Host "[DONE] Installed Order 66 v$ver on Meta Quest 3. Find it under App Library -> Unknown Sources."
