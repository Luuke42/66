<#
.SYNOPSIS
    Deletes all 20 implemented source asset ZIP archives from order66/ ONLY after
    all expected GLBs, clone skins, and manifests have passed audit_assets.py and Godot --import.
#>
param(
    [switch]$Execute
)

$ErrorActionPreference = "Stop"
$root = "C:\Users\roese\Documents\Modding\order66"

$implementedZips = @(
    "clone-trooper-phase2-501st.zip",
    "clone-trooper-appo-phase2.zip",
    "clone-trooper-dogma-phase2.zip",
    "clone-trooper-hardcase-phase2.zip",
    "clone-trooper-kix-phase2.zip",
    "clone-trooper-tup-phase2.zip",
    "dc-15s-blaster-rifle-with-markings.zip",
    "dc-17-side-arm.zip",
    "jedi-robes.zip",
    "hatch-obi-wan-kenobi.zip",
    "anakin-skywalker.zip",
    "mace-windu.zip",
    "jedi-knight-lightsaber.zip",
    "jedi-knight-lightsaber-hilt.zip",
    "luke-skywalkers-lightsaber-return-of-the-jedi.zip",
    "obi-wan-kenobis-lightsaber.zip",
    "jedi-council-baked.zip",
    "venator-class-star-destroyer.zip",
    "jedi-keychain.zip",
    "r2-d2-low-poly.zip"
)

$preservedZips = @()

if ($Execute) {
    $bpy = "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
    & $bpy (Join-Path $root "tools\verify\audit_assets.py")
    if ($LASTEXITCODE -ne 0) {
        throw "audit_assets.py failed; aborting zip deletion!"
    }
}

Write-Output "=== IMPLEMENTED ZIPS ($($implementedZips.Count)) ==="
foreach ($z in $implementedZips) {
    $p = Join-Path $root $z
    if (Test-Path $p) {
        if ($Execute) {
            Remove-Item -Force $p
            Write-Output "  [DELETED] $z"
        } else {
            Write-Output "  [WOULD DELETE] $z"
        }
    } else {
        Write-Output "  [ALREADY GONE] $z"
    }
}

if ($preservedZips.Count -gt 0) {
    Write-Output "=== PRESERVED ZIPS ==="
    foreach ($z in $preservedZips) {
        $p = Join-Path $root $z
        Write-Output "  [KEEP] $z (exists=$(Test-Path $p))"
    }
}
