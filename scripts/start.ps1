$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "Python .venv not found. Run .\scripts\setup.ps1 first."
}

Write-Host "Starting PixelFlow Backend (http://127.0.0.1:8000)..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath "$Root\.venv\Scripts\python.exe" `
    -ArgumentList "$Root\backend\run.py" `
    -WorkingDirectory $Root `
    -PassThru

Write-Host "Starting PixelFlow Frontend (http://127.0.0.1:5173)..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev" `
    -WorkingDirectory "$Root\frontend" `
    -PassThru

Write-Host "Backend PID: $($backendProc.Id) | Frontend PID: $($frontendProc.Id)" -ForegroundColor Green
Write-Host "Open http://127.0.0.1:5173 in your browser. Press Ctrl+C or Enter to stop both servers."

try {
    Read-Host "Press Enter to shut down PixelFlow servers"
} finally {
    if ($backendProc -and -not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force }
    if ($frontendProc -and -not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force }
    Write-Host "PixelFlow servers stopped." -ForegroundColor Yellow
}
