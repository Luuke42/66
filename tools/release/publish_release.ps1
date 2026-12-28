<#
.SYNOPSIS
    Builds, packages, and publishes an Order 66 Windows release to GitHub Releases (Luuke42/66).
.DESCRIPTION
    Exports Order66_Win64.exe + Order66_Win64.pck (unless -SkipExport), stamps the 501st
    Helmet icon and version via rcedit, builds a temporary flat ZIP and release_manifest.json
    outside the git repository, creates or updates GitHub Release vX.Y.Z, uploads both assets,
    optionally installs locally with refreshed Desktop/Start Menu shortcuts, and deletes all
    temporary archives and curl credentials in finally.
#>
param(
    [string]$RepoRoot = "C:\Users\roese\Documents\Modding\order66",
    [string]$TokenFile = "C:\Users\roese\Documents\luuke_access.txt",
    [switch]$SkipExport,
    [switch]$InstallLocal,
    [string]$ReleaseNotes = ""
)

$ErrorActionPreference = "Stop"
$owner = "Luuke42"
$repo = "66"
$godot = "C:\Users\roese\Tools\Godot48\Godot_v4.8-stable_win64_console.exe"
$rcedit = "C:\Users\roese\Tools\rcedit\rcedit-x64.exe"

$ver = (Get-Content -Raw (Join-Path $RepoRoot "VERSION")).Trim()
if ([string]::IsNullOrWhiteSpace($ver)) {
    throw "VERSION file is empty."
}
$tag = "v$ver"
$buildDir = Join-Path $RepoRoot "build"
$exeBuild = Join-Path $buildDir "Order66_Win64.exe"
$pckBuild = Join-Path $buildDir "Order66_Win64.pck"
$icoSrc = Join-Path $RepoRoot "assets\icon.ico"

if (-not $SkipExport) {
    New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
    Write-Host "=== EXPORTING WINDOWS RELEASE v$ver ==="
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $godot --headless --xr-mode off --path $RepoRoot --export-release "Windows Desktop" $exeBuild
    $exportCode = $LASTEXITCODE
    $ErrorActionPreference = $prevPref
    if ($exportCode -ne 0) {
        throw "Godot export failed with exit code $exportCode"
    }

    Write-Host "=== STAMPING ICON & VERSION $ver.0 ==="
    & $rcedit $exeBuild --set-icon $icoSrc --set-file-version "$ver.0" --set-product-version "$ver.0" --set-version-string "ProductName" "Order 66: Fall of the Temple" --set-version-string "FileDescription" "Asymmetric 4 Jedi vs 28 501st Clone Troopers tactical action game"
    if ($LASTEXITCODE -ne 0) {
        throw "rcedit failed with exit code $LASTEXITCODE"
    }
}

foreach ($req in @($exeBuild, $pckBuild, $icoSrc)) {
    if (-not (Test-Path $req)) {
        throw "Required build artifact missing: $req"
    }
}

# Extract release notes from README.md if not explicitly supplied
$bodyText = $ReleaseNotes
if ([string]::IsNullOrWhiteSpace($bodyText)) {
    $readmePath = Join-Path $RepoRoot "README.md"
    if (Test-Path $readmePath) {
        $readmeLines = Get-Content -Path $readmePath -Encoding UTF8
        $capture = $false
        $captured = New-Object System.Collections.Generic.List[string]
        foreach ($line in $readmeLines) {
            if ($line -match "^##\s+Highlights in ``?v$([regex]::Escape($ver))``?") {
                $capture = $true
                continue
            }
            if ($capture -and $line -match "^##\s+") {
                break
            }
            if ($capture) {
                $captured.Add($line)
            }
        }
        $bodyText = ($captured -join "`n").Trim()
    }
    if ([string]::IsNullOrWhiteSpace($bodyText)) {
        $bodyText = "Order 66: Fall of the Temple release $tag."
    }
}

$questApkName = "Order66_Quest3_v$ver.apk"
$questApkPath = Join-Path "C:\Users\roese\AppData\Local\Order66_Build" $questApkName
$hasQuestApk = Test-Path $questApkPath

$stage = Join-Path $env:TEMP "Order66_Release_$ver"
$payloadDir = Join-Path $stage "payload"
$zipName = "Order66_Win64_v$ver.zip"
$zipPath = Join-Path $stage $zipName
$manifestName = "release_manifest.json"
$manifestPath = Join-Path $stage $manifestName
$curlCfg = Join-Path $stage "curl_auth.cfg"
$tok = $null

try {
    if (Test-Path $stage) {
        Remove-Item -Path $stage -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $payloadDir | Out-Null

    Write-Host "=== BUILDING FLAT ZIP ARCHIVE IN TEMP ==="
    Copy-Item -Path $exeBuild -Destination (Join-Path $payloadDir "Order66_Win64.exe") -Force
    Copy-Item -Path $pckBuild -Destination (Join-Path $payloadDir "Order66_Win64.pck") -Force
    Copy-Item -Path $icoSrc -Destination (Join-Path $payloadDir "icon.ico") -Force

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $payloadDir,
        $zipPath,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )

    $zipInfo = Get-Item $zipPath
    $zipSha = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()

    $manifestFiles = @()
    foreach ($fn in @("Order66_Win64.exe", "Order66_Win64.pck", "icon.ico")) {
        $fp = Join-Path $payloadDir $fn
        $fi = Get-Item $fp
        $fsha = (Get-FileHash -Path $fp -Algorithm SHA256).Hash.ToLowerInvariant()
        $manifestFiles += [ordered]@{
            name       = $fn
            sha256     = $fsha
            size_bytes = [int64]$fi.Length
        }
    }

    $manifestObj = [ordered]@{
        version    = $ver
        tag        = $tag
        asset_name = $zipName
        size_bytes = [int64]$zipInfo.Length
        sha256     = $zipSha
        files      = $manifestFiles
    }
    if ($hasQuestApk) {
        $qInfo = Get-Item $questApkPath
        $qSha = (Get-FileHash -Path $questApkPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $manifestObj["quest3_apk"] = [ordered]@{
            name       = $questApkName
            sha256     = $qSha
            size_bytes = [int64]$qInfo.Length
        }
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($manifestPath, ($manifestObj | ConvertTo-Json -Depth 4), $utf8NoBom)
    Write-Host ("Archive ready: " + $zipName + " (" + [math]::Round($zipInfo.Length / 1MB, 2) + " MB, sha256=" + $zipSha.Substring(0, 12) + "...)")

    if (-not (Test-Path $TokenFile)) {
        throw "GitHub token file missing: $TokenFile"
    }
    $tok = (Get-Content -Path $TokenFile | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -First 1).Trim()
    if ([string]::IsNullOrWhiteSpace($tok)) {
        throw "GitHub token file is empty."
    }

    $cfgContent = @(
        "header = `"Authorization: Bearer $tok`""
        "header = `"User-Agent: Order66-ReleasePublisher`""
        "header = `"Accept: application/vnd.github+json`""
    ) -join "`n"
    [System.IO.File]::WriteAllText($curlCfg, $cfgContent, $utf8NoBom)

    function Invoke-GitHubApi([string]$Method, [string]$Url, [string]$JsonBodyPath = "") {
        $outFile = Join-Path $stage "api_resp.json"
        if (Test-Path $outFile) { Remove-Item $outFile -Force }
        $argsList = @("-sS", "-K", $curlCfg, "-X", $Method, "-o", $outFile, "-w", "%{http_code}")
        if (-not [string]::IsNullOrWhiteSpace($JsonBodyPath)) {
            $argsList += @("-H", "Content-Type: application/json", "--data-binary", "@$JsonBodyPath")
        }
        $argsList += $Url
        $httpCode = (& curl.exe @argsList).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "curl failed ($LASTEXITCODE) calling $Method $Url"
        }
        $respText = if (Test-Path $outFile) { Get-Content -Raw -Encoding UTF8 $outFile } else { "" }
        return @{ Code = [int]$httpCode; Body = $respText }
    }

    Write-Host "=== CREATING OR UPDATING GITHUB RELEASE $tag ==="
    $getRel = Invoke-GitHubApi -Method "GET" -Url "https://api.github.com/repos/$owner/$repo/releases/tags/$tag"
    $releaseId = $null
    if ($getRel.Code -eq 200) {
        $relObj = $getRel.Body | ConvertFrom-Json
        $releaseId = $relObj.id
        Write-Host "Existing release found (id=$releaseId); updating body and replacing matching assets."
        $patchPayload = [ordered]@{
            name = "Order 66: Fall of the Temple $tag"
            body = $bodyText
        }
        $patchPath = Join-Path $stage "patch_body.json"
        [System.IO.File]::WriteAllText($patchPath, ($patchPayload | ConvertTo-Json -Depth 3), $utf8NoBom)
        $patchRes = Invoke-GitHubApi -Method "PATCH" -Url "https://api.github.com/repos/$owner/$repo/releases/$releaseId" -JsonBodyPath $patchPath
        if ($patchRes.Code -lt 200 -or $patchRes.Code -ge 300) {
            throw "Failed updating release $tag (HTTP $($patchRes.Code)): $($patchRes.Body)"
        }
        foreach ($asset in $relObj.assets) {
            if ($asset.name -eq $zipName -or $asset.name -eq $manifestName -or ($hasQuestApk -and $asset.name -eq $questApkName)) {
                $delRes = Invoke-GitHubApi -Method "DELETE" -Url "https://api.github.com/repos/$owner/$repo/releases/assets/$($asset.id)"
                if ($delRes.Code -lt 200 -or $delRes.Code -ge 300) {
                    throw "Failed deleting old asset $($asset.name) (HTTP $($delRes.Code))"
                }
            }
        }
    } elseif ($getRel.Code -eq 404) {
        $createPayload = [ordered]@{
            tag_name         = $tag
            target_commitish = "main"
            name             = "Order 66: Fall of the Temple $tag"
            body             = $bodyText
            draft            = $false
            prerelease       = $false
        }
        $createPath = Join-Path $stage "create_body.json"
        [System.IO.File]::WriteAllText($createPath, ($createPayload | ConvertTo-Json -Depth 3), $utf8NoBom)
        $createRes = Invoke-GitHubApi -Method "POST" -Url "https://api.github.com/repos/$owner/$repo/releases" -JsonBodyPath $createPath
        if ($createRes.Code -lt 200 -or $createRes.Code -ge 300) {
            throw "Failed creating release $tag (HTTP $($createRes.Code)): $($createRes.Body)"
        }
        $relObj = $createRes.Body | ConvertFrom-Json
        $releaseId = $relObj.id
        Write-Host "Created release $tag (id=$releaseId)."
    } else {
        throw "Unexpected HTTP $($getRel.Code) checking release ${tag}: $($getRel.Body)"
    }

    Write-Host "=== UPLOADING RELEASE ASSETS ==="
    $uploads = @(
        @{ Path = $zipPath; Name = $zipName; ContentType = "application/zip" },
        @{ Path = $manifestPath; Name = $manifestName; ContentType = "application/json" }
    )
    if ($hasQuestApk) {
        $uploads += @{ Path = $questApkPath; Name = $questApkName; ContentType = "application/vnd.android.package-archive" }
    }
    foreach ($upload in $uploads) {
        $uploadUrl = "https://uploads.github.com/repos/$owner/$repo/releases/$releaseId/assets?name=$($upload.Name)"
        $upOut = Join-Path $stage "upload_resp.json"
        if (Test-Path $upOut) { Remove-Item $upOut -Force }
        $upCode = (& curl.exe -sS -K $curlCfg -X POST -H "Content-Type: $($upload.ContentType)" --data-binary "@$($upload.Path)" -o $upOut -w "%{http_code}" $uploadUrl).Trim()
        if ($LASTEXITCODE -ne 0 -or [int]$upCode -lt 200 -or [int]$upCode -ge 300) {
            $errBody = if (Test-Path $upOut) { Get-Content -Raw -Encoding UTF8 $upOut } else { "" }
            throw "Asset upload failed for $($upload.Name) (HTTP $upCode): $errBody"
        }
        Write-Host "Uploaded $($upload.Name) (HTTP $upCode)."
    }

    if ($InstallLocal) {
        Write-Host "=== INSTALLING LOCALLY TO %LOCALAPPDATA%\Order66 ==="
        $install = Join-Path $env:LOCALAPPDATA "Order66"
        Get-Process -Name "Order66_Win64" -ErrorAction SilentlyContinue | Stop-Process -Force
        New-Item -ItemType Directory -Force -Path $install | Out-Null
        Copy-Item -Path (Join-Path $buildDir "*") -Destination $install -Recurse -Force
        Copy-Item -Path $icoSrc -Destination (Join-Path $install "icon.ico") -Force

        $desktop = [Environment]::GetFolderPath("Desktop")
        $startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Order 66 - Fall of the Temple"
        New-Item -ItemType Directory -Force -Path $startMenu | Out-Null
        Get-ChildItem -Path $desktop -Filter "Order 66*.lnk" -ErrorAction SilentlyContinue | Remove-Item -Force
        Get-ChildItem -Path $startMenu -Filter "Order 66*.lnk" -ErrorAction SilentlyContinue | Remove-Item -Force
        $ws = New-Object -ComObject WScript.Shell
        $exeInst = Join-Path $install "Order66_Win64.exe"
        foreach ($lnkPath in @((Join-Path $desktop "Order 66 - Fall of the Temple ($tag).lnk"), (Join-Path $startMenu "Order 66 - Fall of the Temple ($tag).lnk"))) {
            $sc = $ws.CreateShortcut($lnkPath)
            $sc.TargetPath = $exeInst
            $sc.Arguments = "--xr-mode off"
            $sc.WorkingDirectory = $install
            $sc.IconLocation = (Join-Path $install "icon.ico") + ",0"
            $sc.Description = "Order 66: Fall of the Temple ($tag)"
            $sc.Save()
        }
        foreach ($vrLnkPath in @((Join-Path $desktop "Order 66 - VR Mode ($tag).lnk"), (Join-Path $startMenu "Order 66 - VR Mode ($tag).lnk"))) {
            $scVr = $ws.CreateShortcut($vrLnkPath)
            $scVr.TargetPath = $exeInst
            $scVr.Arguments = "--xr-mode on"
            $scVr.WorkingDirectory = $install
            $scVr.IconLocation = (Join-Path $install "icon.ico") + ",0"
            $scVr.Description = "Order 66: Fall of the Temple VR Mode ($tag)"
            $scVr.Save()
        }
        & ie4uinit.exe -show | Out-Null
        Write-Host "Installed locally at $exeInst"
    }

    Write-Host "=== RELEASE $tag PUBLISHED: https://github.com/$owner/$repo/releases/tag/$tag ==="
} finally {
    if (Test-Path $curlCfg) { Remove-Item -Path $curlCfg -Force -ErrorAction SilentlyContinue }
    $tok = $null
    if (Test-Path $stage) { Remove-Item -Path $stage -Recurse -Force -ErrorAction SilentlyContinue }
}
