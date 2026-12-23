<#
.SYNOPSIS
    Runs the full Order 66 Stage 4 verification pipeline:
      1. audit_assets.py (GLB magic, budgets <= 25 MB, manifests, clone skins, Blender renders)
      2. check_contracts.py (scene ext_resources, group parity, zero trick overlays, 25 MB cap)
      3. Godot 4.8 headless --import
      4. run_headless_tests.gd (mechanics, config, input, rules, level spawns)
      5. test_gameplay_sim.gd (live 32-actor 4v28 combat simulation)
      6. (Optional -CaptureVulkan) capture_views.gd (real GPU Vulkan PNG renders)
#>
param(
    [switch]$CaptureVulkan
)

$ErrorActionPreference = "Stop"
$root = "C:\Users\roese\Documents\Modding\order66"
$bpy = "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
$godot = "C:\Users\roese\Tools\Godot48\Godot_v4.8-stable_win64_console.exe"

Write-Output "=== [1/6] ASSET & MANIFEST AUDIT ==="
& $bpy (Join-Path $root "tools\verify\audit_assets.py")
if ($LASTEXITCODE -ne 0) {
    throw "Asset audit failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [2/6] CONTRACT & WORKSPACE-RULE CHECK ==="
& $bpy (Join-Path $root "tools\verify\check_contracts.py")
if ($LASTEXITCODE -ne 0) {
    throw "Contract check failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [3/6] GODOT 4.8 HEADLESS IMPORT ==="
& $godot --headless --xr-mode off --path $root --import
if ($LASTEXITCODE -ne 0) {
    throw "Godot import failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [4/6] AUTOMATED HEADLESS TESTS ==="
& $godot --headless --xr-mode off --path $root --script "res://tools/verify/run_headless_tests.gd"
if ($LASTEXITCODE -ne 0) {
    throw "Headless tests failed (exit $LASTEXITCODE)"
}

Write-Output "`n=== [5/6] 32-ACTOR LIVE AI SIMULATION TEST ==="
& $godot --headless --xr-mode off --path $root --script "res://tools/verify/test_gameplay_sim.gd"
if ($LASTEXITCODE -ne 0) {
    throw "Gameplay simulation test failed (exit $LASTEXITCODE)"
}

if ($CaptureVulkan) {
    Write-Output "`n=== [6/6] VULKAN SCREENSHOT CAPTURE ==="
    & $godot --xr-mode off --path $root --script "res://tools/verify/capture_views.gd"
    if ($LASTEXITCODE -ne 0) {
        throw "Vulkan capture failed (exit $LASTEXITCODE)"
    }
}

Write-Output "`n[DONE] Order 66 verification pipeline succeeded."
