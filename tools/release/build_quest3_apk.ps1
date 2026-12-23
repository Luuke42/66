<#
.SYNOPSIS
    Builds and verifies the signed ARM64 Meta Quest 3 Standalone APK for Order 66.
#>
param(
    [string]$RepoRoot = "C:\Users\roese\Documents\Modding\order66",
    [string]$OutDir = "C:\Users\roese\AppData\Local\Order66_Build"
)

$ErrorActionPreference = "Stop"
$godot = "C:\Users\roese\Tools\Godot48\Godot_v4.8-stable_win64_console.exe"
$ver = (Get-Content -Raw (Join-Path $RepoRoot "VERSION")).Trim()
$apkOut = Join-Path $OutDir "Order66_Quest3_v$ver.apk"

# Locate JDK 17 & Android SDK
$jdkHome = $null
foreach ($cand in @(
    $env:JAVA_HOME,
    (Get-ChildItem "C:\Program Files\Eclipse Adoptium" -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName),
    "C:\Users\roese\Tools\jdk-17"
)) {
    if ($cand -and (Test-Path (Join-Path $cand "bin\javac.exe"))) { $jdkHome = $cand; break }
}
if (-not $jdkHome) { throw "JDK 17 not found. Run setup_quest3_toolchain.ps1 first." }
$sdkRoot = Join-Path $env:LOCALAPPDATA "Android\Sdk"
if (-not (Test-Path $sdkRoot)) { throw "Android SDK not found at $sdkRoot. Run setup_quest3_toolchain.ps1 first." }

$env:JAVA_HOME = $jdkHome
$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$env:Path = "$jdkHome\bin;$sdkRoot\platform-tools;$env:Path"

$relKeystore = Join-Path $env:USERPROFILE ".android\order66_release.keystore"
$dbgKeystore = Join-Path $env:USERPROFILE ".android\debug.keystore"
if (Test-Path $relKeystore) {
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_PATH = $relKeystore
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_USER = "order66release"
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_PASSWORD = "order66release"
} elseif (Test-Path $dbgKeystore) {
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_PATH = $dbgKeystore
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_USER = "androiddebugkey"
    $env:GODOT_ANDROID_KEYSTORE_RELEASE_PASSWORD = "android"
}

# Unpack android_source.zip into gitignored android/build if missing
$androidBuildDir = Join-Path $RepoRoot "android\build"
$androidSrcZip = "$env:APPDATA\Godot\export_templates\4.8.stable\android_source.zip"
if (-not (Test-Path (Join-Path $androidBuildDir "build.gradle"))) {
    if (-not (Test-Path $androidSrcZip)) {
        throw "android_source.zip missing at $androidSrcZip. Run setup_quest3_toolchain.ps1 first."
    }
    Write-Host "=== UNPACKING GODOT 4.8 ANDROID GRADLE TEMPLATE ==="
    New-Item -ItemType Directory -Force -Path $androidBuildDir | Out-Null
    Expand-Archive -Path $androidSrcZip -DestinationPath $androidBuildDir -Force
    $verFile = Join-Path $RepoRoot "android\.build_version"
    [System.IO.File]::WriteAllText($verFile, "4.8.stable", (New-Object System.Text.UTF8Encoding($false)))
    $gdIgnore = Join-Path $RepoRoot "android\.gdignore"
    if (-not (Test-Path $gdIgnore)) { New-Item -ItemType File -Force -Path $gdIgnore | Out-Null }
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
if (Test-Path $apkOut) { Remove-Item -Force $apkOut }

Write-Host "=== EXPORTING META QUEST 3 ARM64 APK v$ver ==="
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $godot --headless --xr-mode off --path $RepoRoot --export-release "Meta Quest 3" $apkOut
$code = $LASTEXITCODE
$ErrorActionPreference = $prev
if ($code -ne 0) {
    throw "Godot Android export failed with exit code $code"
}
if (-not (Test-Path $apkOut)) {
    throw "Expected APK missing: $apkOut"
}

Write-Host "=== VERIFYING APK STRUCTURE & SIGNATURE ==="
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($apkOut)
$hasManifest = $false
$hasArm64So = $false
try {
    foreach ($e in $zip.Entries) {
        if ($e.FullName -eq "AndroidManifest.xml") { $hasManifest = $true }
        if ($e.FullName -eq "lib/arm64-v8a/libgodot_android.so") { $hasArm64So = $true }
    }
} finally {
    $zip.Dispose()
}
if (-not $hasManifest -or -not $hasArm64So) {
    throw "APK integrity check failed (AndroidManifest=$hasManifest, arm64_so=$hasArm64So)"
}

$apksigner = @(
    (Join-Path $sdkRoot "build-tools\36.1.0\apksigner.bat"),
    (Join-Path $sdkRoot "build-tools\34.0.0\apksigner.bat")
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($apksigner) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $apksigner verify --print-certs $apkOut
    $sigRc = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($sigRc -ne 0) { throw "apksigner verification failed (exit $sigRc)" }
}

$mb = [math]::Round((Get-Item $apkOut).Length / 1MB, 2)
Write-Host "[DONE] Verified Quest 3 APK: $apkOut ($mb MB)"
