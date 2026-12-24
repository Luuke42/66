param(
    [int]$Port = 17777,
    [int]$TimeoutSec = 55
)

$ErrorActionPreference = 'Stop'
$godot = 'C:\Users\roese\Tools\Godot48\Godot_v4.8-stable_win64_console.exe'
$proj  = 'C:\Users\roese\Documents\Modding\order66'

$hostOut = [System.IO.Path]::GetTempFileName()
$hostErr = [System.IO.Path]::GetTempFileName()
$cliOut  = [System.IO.Path]::GetTempFileName()
$cliErr  = [System.IO.Path]::GetTempFileName()

$hostProc = $null
$cliProc  = $null

try {
    Write-Host "=== Order 66 ENet Multiplayer Loopback Test (UDP 127.0.0.1:$Port) ==="
    $hostArgs = @('--xr-mode', 'off', '--headless', '--path', $proj, '--script', 'res://tools/verify/mp_loopback_peer.gd', '--', '--role=host', "--port=$Port")
    $hostProc = Start-Process -FilePath $godot -ArgumentList $hostArgs -NoNewWindow -PassThru -RedirectStandardOutput $hostOut -RedirectStandardError $hostErr
    $null = $hostProc.Handle

    Start-Sleep -Milliseconds 2500

    $cliArgs = @('--xr-mode', 'off', '--headless', '--path', $proj, '--script', 'res://tools/verify/mp_loopback_peer.gd', '--', '--role=client', "--port=$Port")
    $cliProc = Start-Process -FilePath $godot -ArgumentList $cliArgs -NoNewWindow -PassThru -RedirectStandardOutput $cliOut -RedirectStandardError $cliErr
    $null = $cliProc.Handle

    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ($hostProc.HasExited -and $cliProc.HasExited) {
            break
        }
        Start-Sleep -Milliseconds 250
    }

    $timedOut = $false
    if (-not $hostProc.HasExited) {
        $timedOut = $true
        Stop-Process -Id $hostProc.Id -Force -ErrorAction SilentlyContinue
    }
    if (-not $cliProc.HasExited) {
        $timedOut = $true
        Stop-Process -Id $cliProc.Id -Force -ErrorAction SilentlyContinue
    }

    Write-Host "`n--- HOST STDOUT ---"
    Get-Content $hostOut -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    $hErrText = (Get-Content $hostErr -Raw -ErrorAction SilentlyContinue)
    if (-not [string]::IsNullOrWhiteSpace($hErrText)) {
        Write-Host "--- HOST STDERR ---"
        Write-Host $hErrText
    }

    Write-Host "`n--- CLIENT STDOUT ---"
    Get-Content $cliOut -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    $cErrText = (Get-Content $cliErr -Raw -ErrorAction SilentlyContinue)
    if (-not [string]::IsNullOrWhiteSpace($cErrText)) {
        Write-Host "--- CLIENT STDERR ---"
        Write-Host $cErrText
    }

    if ($timedOut) {
        Write-Error "Multiplayer loopback test TIMED OUT after ${TimeoutSec}s."
        exit 2
    }

    $hostProc.WaitForExit()
    $cliProc.WaitForExit()
    $hCode = $hostProc.ExitCode
    $cCode = $cliProc.ExitCode
    Write-Host "`nHost ExitCode=$hCode | Client ExitCode=$cCode"
    if ($hCode -ne 0 -or $cCode -ne 0) {
        exit 1
    }
    Write-Host "RESULT: PASS (Two-process ENet Host + Client loopback verified)"
    exit 0
}
finally {
    Remove-Item $hostOut, $hostErr, $cliOut, $cliErr -Force -ErrorAction SilentlyContinue
}
