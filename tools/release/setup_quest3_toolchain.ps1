<#
.SYNOPSIS
    Installs and configures the Meta Quest 3 Standalone APK toolchain for Order 66 (Godot 4.8).
.DESCRIPTION
    1. Downloads latest godotopenxrvendorsaddon.zip into %TEMP%, extracts addons/godotopenxrvendors/.
    2. Ensures JDK 17 is installed (Temurin 17 via winget or portable ZIP) and exports JAVA_HOME.
    3. Ensures Android SDK (%LOCALAPPDATA%\Android\Sdk) with cmdline-tools, platform-tools,
       platforms;android-34, build-tools;34.0.0, and debug.keystore.
    4. Extracts Godot 4.8 Android export templates into %APPDATA%\Godot\export_templates\4.8.stable\.
    5. Updates %APPDATA%\Godot\editor_settings-4.8.tres with SDK / JDK / keystore paths.
    All temporary archives are downloaded outside the repo and deleted in finally.
#>
param(
    [string]$RepoRoot = "C:\Users\roese\Documents\Modding\order66",
    [string]$GodotTemplatesDir = "$env:APPDATA\Godot\export_templates\4.8.stable"
)

$ErrorActionPreference = "Stop"
$stage = Join-Path $env:TEMP "Order66_Quest3_Setup"
New-Item -ItemType Directory -Force -Path $stage | Out-Null

function Run-Native([string]$FilePath, [string[]]$ArgsList) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $FilePath @ArgsList
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    return $code
}

try {
    # 1. Godot OpenXR Vendors Plugin (latest v5.x for Godot 4.6/4.8)
    $addonDest = Join-Path $RepoRoot "addons\godotopenxrvendors"
    if (-not (Test-Path (Join-Path $addonDest "plugin.gdextension"))) {
        Write-Host "=== [1/5] INSTALLING GODOT OPENXR VENDORS PLUGIN ==="
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/GodotVR/godot_openxr_vendors/releases/latest" -Headers @{"User-Agent"="Order66-Toolchain"}
        $asset = $rel.assets | Where-Object { $_.name -eq "godotopenxrvendorsaddon.zip" } | Select-Object -First 1
        if ($null -eq $asset) {
            throw "godotopenxrvendorsaddon.zip not found in latest release $($rel.tag_name)."
        }
        $addonZip = Join-Path $stage "godotopenxrvendorsaddon.zip"
        $addonUnpack = Join-Path $stage "vendors_unpack"
        Write-Host "Downloading $($rel.tag_name) -> $addonZip"
        $rc = Run-Native "curl.exe" @("-fL", "-o", $addonZip, $asset.browser_download_url)
        if ($rc -ne 0) { throw "Failed downloading OpenXR vendors plugin (curl exit $rc)" }
        if (Test-Path $addonUnpack) { Remove-Item -Recurse -Force $addonUnpack }
        Expand-Archive -Path $addonZip -DestinationPath $addonUnpack -Force
        $srcDir = Get-ChildItem -Path $addonUnpack -Directory -Recurse | Where-Object { $_.Name -eq "godotopenxrvendors" -and (Test-Path (Join-Path $_.FullName "plugin.gdextension")) } | Select-Object -First 1
        if ($null -eq $srcDir) { throw "Could not find godotopenxrvendors/plugin.gdextension inside extracted archive." }
        New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot "addons") | Out-Null
        if (Test-Path $addonDest) { Remove-Item -Recurse -Force $addonDest }
        Copy-Item -Path $srcDir.FullName -Destination $addonDest -Recurse -Force
        Remove-Item -Force $addonZip -ErrorAction SilentlyContinue
        Write-Host "Installed OpenXR Vendors $($rel.tag_name) to $addonDest"
    } else {
        Write-Host "=== [1/5] OPENXR VENDORS PLUGIN ALREADY PRESENT ==="
    }

    # 2. JDK 17
    Write-Host "=== [2/5] CHECKING JDK 17 ==="
    $jdkHome = $null
    $candidates = @()
    if ($env:JAVA_HOME) { $candidates += $env:JAVA_HOME }
    $candidates += (Get-ChildItem "C:\Program Files\Eclipse Adoptium" -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)
    $candidates += (Get-ChildItem "C:\Users\roese\Tools" -Directory -Filter "jdk-17*" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName)
    foreach ($c in $candidates) {
        if ($c -and (Test-Path (Join-Path $c "bin\javac.exe"))) { $jdkHome = $c; break }
    }
    if (-not $jdkHome) {
        Write-Host "Downloading Adoptium Temurin JDK 17 portable ZIP..."
        $jdkZip = Join-Path $stage "temurin17.zip"
        $jdkUrl = "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse?project=jdk"
        $rc2 = Run-Native "curl.exe" @("-fL", "-o", $jdkZip, $jdkUrl)
        if ($rc2 -ne 0) { throw "Failed downloading Temurin JDK 17 (curl exit $rc2)" }
        $jdkOut = "C:\Users\roese\Tools\jdk-17"
        $jdkTmp = Join-Path $stage "jdk_unpack"
        if (Test-Path $jdkTmp) { Remove-Item -Recurse -Force $jdkTmp }
        Expand-Archive -Path $jdkZip -DestinationPath $jdkTmp -Force
        $inner = Get-ChildItem $jdkTmp -Directory | Select-Object -First 1
        New-Item -ItemType Directory -Force -Path "C:\Users\roese\Tools" | Out-Null
        if (Test-Path $jdkOut) { Remove-Item -Recurse -Force $jdkOut }
        Move-Item -Path $inner.FullName -Destination $jdkOut -Force
        $jdkHome = $jdkOut
        Remove-Item -Force $jdkZip -ErrorAction SilentlyContinue
    }
    Write-Host "JDK_HOME=$jdkHome"
    $env:JAVA_HOME = $jdkHome
    $env:Path = "$jdkHome\bin;$env:Path"

    # 3. Android SDK & Debug Keystore
    Write-Host "=== [3/5] CHECKING ANDROID SDK 34 ==="
    $sdkRoot = Join-Path $env:LOCALAPPDATA "Android\Sdk"
    $sdkMgr = Join-Path $sdkRoot "cmdline-tools\latest\bin\sdkmanager.bat"
    if (-not (Test-Path $sdkMgr)) {
        New-Item -ItemType Directory -Force -Path (Join-Path $sdkRoot "cmdline-tools") | Out-Null
        $cltZip = Join-Path $stage "cmdline-tools.zip"
        $cltUrl = "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"
        Write-Host "Downloading Android commandlinetools..."
        $rc = Run-Native "curl.exe" @("-fL", "-o", $cltZip, $cltUrl)
        if ($rc -ne 0) { throw "Failed downloading Android cmdline-tools (curl exit $rc)" }
        $cltTmp = Join-Path $stage "clt_unpack"
        if (Test-Path $cltTmp) { Remove-Item -Recurse -Force $cltTmp }
        Expand-Archive -Path $cltZip -DestinationPath $cltTmp -Force
        $latestDest = Join-Path $sdkRoot "cmdline-tools\latest"
        if (Test-Path $latestDest) { Remove-Item -Recurse -Force $latestDest }
        Move-Item -Path (Join-Path $cltTmp "cmdline-tools") -Destination $latestDest -Force
        Remove-Item -Force $cltZip -ErrorAction SilentlyContinue
    }
    $env:ANDROID_HOME = $sdkRoot
    $env:ANDROID_SDK_ROOT = $sdkRoot

    Write-Host "Accepting Android SDK licenses & installing platform-tools, android-34, build-tools;34.0.0..."
    $yesFile = Join-Path $stage "yes.txt"
    [System.IO.File]::WriteAllText($yesFile, ("y`r`n" * 100), [System.Text.Encoding]::ASCII)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    cmd.exe /c "`"$sdkMgr`" --sdk_root=`"$sdkRoot`" --licenses < `"$yesFile`"" | Out-Null
    cmd.exe /c "`"$sdkMgr`" --sdk_root=`"$sdkRoot`" `"platform-tools`" `"platforms;android-34`" `"platforms;android-36`" `"build-tools;36.1.0`" < `"$yesFile`""
    $sdkRc = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($sdkRc -ne 0) { throw "sdkmanager failed with exit code $sdkRc" }

    $keystore = Join-Path $env:USERPROFILE ".android\debug.keystore"
    $keytool = Join-Path $jdkHome "bin\keytool.exe"
    if (-not (Test-Path $keystore)) {
        New-Item -ItemType Directory -Force -Path (Split-Path $keystore -Parent) | Out-Null
        $rc = Run-Native $keytool @(
            "-genkey", "-v", "-keystore", $keystore,
            "-storepass", "android", "-alias", "androiddebugkey",
            "-keypass", "android", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "10000", "-dname", "CN=Android Debug,O=Android,C=US"
        )
        if ($rc -ne 0) { throw "keytool (debug) failed with exit code $rc" }
    }
    Write-Host "KEYSTORE=$keystore"

    $relKeystore = Join-Path $env:USERPROFILE ".android\order66_release.keystore"
    if (-not (Test-Path $relKeystore)) {
        New-Item -ItemType Directory -Force -Path (Split-Path $relKeystore -Parent) | Out-Null
        $rc = Run-Native $keytool @(
            "-genkey", "-v", "-keystore", $relKeystore,
            "-storepass", "order66release", "-alias", "order66release",
            "-keypass", "order66release", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "10000", "-dname", "CN=Order66,O=Luuke42,C=US"
        )
        if ($rc -ne 0) { throw "keytool (release) failed with exit code $rc" }
    }
    Write-Host "RELEASE_KEYSTORE=$relKeystore"

    # 4. Godot 4.8 Android Export Templates
    Write-Host "=== [4/5] CHECKING GODOT 4.8 ANDROID TEMPLATES ==="
    New-Item -ItemType Directory -Force -Path $GodotTemplatesDir | Out-Null
    $needDebug = -not (Test-Path (Join-Path $GodotTemplatesDir "android_debug.apk"))
    $needRel = -not (Test-Path (Join-Path $GodotTemplatesDir "android_release.apk"))
    $needSrc = -not (Test-Path (Join-Path $GodotTemplatesDir "android_source.zip"))
    if ($needDebug -or $needRel -or $needSrc) {
        $tpzPath = Join-Path $stage "Godot_v4.8-stable_export_templates.tpz"
        $tpzUrl = "https://github.com/godotengine/godot/releases/download/4.8-stable/Godot_v4.8-stable_export_templates.tpz"
        Write-Host "Downloading Godot 4.8 export templates (~1.3 GB)..."
        $rc = Run-Native "curl.exe" @("-fL", "-o", $tpzPath, $tpzUrl)
        if ($rc -ne 0) { throw "Failed downloading Godot 4.8 export templates (curl exit $rc)" }
        Write-Host "Extracting ONLY Android template files to $GodotTemplatesDir ..."
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tpzPath)
        try {
            foreach ($entry in $zip.Entries) {
                if ($entry.FullName -match "^templates/(android_debug\.apk|android_release\.apk|android_source\.zip|version\.txt)$") {
                    $destFile = Join-Path $GodotTemplatesDir (Split-Path $entry.FullName -Leaf)
                    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $destFile, $true)
                    Write-Host "  Extracted $($entry.FullName)"
                }
            }
        } finally {
            $zip.Dispose()
        }
        Remove-Item -Force $tpzPath -ErrorAction SilentlyContinue
    } else {
        Write-Host "Android templates already installed."
    }

    # 5. Update Godot 4.8 editor_settings-4.8.tres
    Write-Host "=== [5/5] UPDATING GODOT 4.8 EDITOR SETTINGS ==="
    $esPath = "$env:APPDATA\Godot\editor_settings-4.8.tres"
    New-Item -ItemType Directory -Force -Path (Split-Path $esPath -Parent) | Out-Null
    $sdkFwd = $sdkRoot.Replace("\", "/")
    $jdkFwd = $jdkHome.Replace("\", "/")
    $ksFwd = $keystore.Replace("\", "/")
    $settings = @{
        'export/android/java_sdk_path' = "`"$jdkFwd`""
        'export/android/android_sdk_path' = "`"$sdkFwd`""
        'export/android/debug_keystore' = "`"$ksFwd`""
        'export/android/debug_keystore_user' = '"androiddebugkey"'
        'export/android/debug_keystore_pass' = '"android"'
    }
    if (Test-Path $esPath) {
        $lines = Get-Content -Path $esPath -Encoding UTF8
        $outLines = New-Object System.Collections.Generic.List[string]
        $seen = @{}
        foreach ($line in $lines) {
            $matched = $false
            foreach ($k in $settings.Keys) {
                if ($line.StartsWith("$k =")) {
                    $outLines.Add("$k = $($settings[$k])")
                    $seen[$k] = $true
                    $matched = $true
                    break
                }
            }
            if (-not $matched) { $outLines.Add($line) }
        }
        foreach ($k in $settings.Keys) {
            if (-not $seen.ContainsKey($k)) { $outLines.Add("$k = $($settings[$k])") }
        }
        [System.IO.File]::WriteAllLines($esPath, $outLines, (New-Object System.Text.UTF8Encoding($false)))
    } else {
        $body = "[gd_resource type=`"EditorSettings`" format=3]`n`n[resource]`n"
        foreach ($k in $settings.Keys) { $body += "$k = $($settings[$k])`n" }
        [System.IO.File]::WriteAllText($esPath, $body, (New-Object System.Text.UTF8Encoding($false)))
    }
    Write-Host "Updated $esPath"
    Write-Host "[DONE] Meta Quest 3 toolchain ready."
} finally {
    if (Test-Path $stage) { Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue }
}
