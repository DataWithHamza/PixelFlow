param(
    [switch]$SkipFrontendInstall
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== PixelFlow Setup ===" -ForegroundColor Cyan

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)..."
    python -m venv .venv
}

Write-Host "Installing Python backend dependencies..."
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\pip.exe install -r backend\requirements.txt

if (-not $SkipFrontendInstall) {
    Write-Host "Installing Node.js frontend dependencies..."
    Push-Location frontend
    npm ci
    Pop-Location
}

Write-Host "Setup complete. Run .\scripts\start.ps1 to launch PixelFlow." -ForegroundColor Green
