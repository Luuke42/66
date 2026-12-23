<#
.SYNOPSIS
    Runs the full Order 66 Stage 4 verification pipeline:
      1. audit_assets.py (GLB magic, budgets <= 25 MB, manifests, Blender renders)
      2. Godot 4.8 headless --import
      3. run_headless_tests.gd
      4. (Optional -CaptureVulkan) capture_views.gd (real GPU Vulkan PNG renders)
#>
param(
    [switch]$CaptureVulkan
)

$ErrorActionPreference = "Stop"
$root = "C:\Users\roese\Documents\Modding\order66"
$bpy = "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
$godot = "C:\Users\roese\Tools\Godot48\Godot_v4.8-stable_win64_console.exe"

Write-Output "=== [1/4] ASSET & MANIFEST AUDIT ==="
& $bpy (Join-Path $root "tools\verify\audit_assets.py")
if ($LASTEXITCODE -ne 0) {
    throw "Asset audit failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [2/4] GODOT 4.8 HEADLESS IMPORT ==="
& $godot --headless --path $root --import
if ($LASTEXITCODE -ne 0) {
    throw "Godot import failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [3/4] AUTOMATED HEADLESS TESTS ==="
& $godot --headless --path $root --script "res://tools/verify/run_headless_tests.gd"
if ($LASTEXITCODE -ne 0) {
    throw "Headless tests failed (exit $LASTEXITCODE)"
}

if ($CaptureVulkan) {
    Write-Output "`n=== [4/4] VULKAN SCREENSHOT CAPTURE ==="
    & $godot --path $root --script "res://tools/verify/capture_views.gd"
    if ($LASTEXITCODE -ne 0) {
        throw "Vulkan capture failed (exit $LASTEXITCODE)"
    }
}

Write-Output "`n[DONE] Order 66 verification pipeline succeeded."
