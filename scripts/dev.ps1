# Hummy — avvio rapido demo (Windows / PowerShell)
# Uso:  .\scripts\dev.ps1            (dev, hot reload)
#       .\scripts\dev.ps1 -Prod      (build + produzione, consigliato per il pitch)
param(
  [switch]$Prod
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$logs = Join-Path $root ".logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null

if (-not (Test-Path (Join-Path $root ".env"))) {
  Write-Host "File .env mancante. Copia .env.example in .env e compila le chiavi." -ForegroundColor Red
  exit 1
}

$backendPython = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $backendPython)) {
  Write-Host "Venv backend mancante. Esegui:" -ForegroundColor Yellow
  Write-Host "  cd backend; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
  exit 1
}

Write-Host "Avvio backend su http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$backend = Start-Process -FilePath $backendPython `
  -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" `
  -WorkingDirectory (Join-Path $root "backend") `
  -RedirectStandardOutput (Join-Path $logs "backend.log") `
  -RedirectStandardError (Join-Path $logs "backend.err.log") `
  -WindowStyle Hidden -PassThru
$backend.Id | Set-Content -Path (Join-Path $logs "backend.pid") -Encoding utf8

$frontendDir = Join-Path $root "frontend"
if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
  Write-Host "Installazione dipendenze frontend..." -ForegroundColor Cyan
  Push-Location $frontendDir
  npm install
  Pop-Location
}

if ($Prod) {
  Write-Host "Build frontend (produzione)..." -ForegroundColor Cyan
  Push-Location $frontendDir
  npm run build
  Pop-Location
  Write-Host "Avvio frontend produzione su http://localhost:3000 ..." -ForegroundColor Cyan
  $frontend = Start-Process -FilePath "npm.cmd" -ArgumentList "run","start","--","--port","3000" `
    -WorkingDirectory $frontendDir `
    -RedirectStandardOutput (Join-Path $logs "frontend.log") `
    -RedirectStandardError (Join-Path $logs "frontend.err.log") `
    -WindowStyle Hidden -PassThru
  $frontend.Id | Set-Content -Path (Join-Path $logs "frontend.pid") -Encoding utf8
} else {
  Write-Host "Avvio frontend dev su http://localhost:3000 ..." -ForegroundColor Cyan
  $frontend = Start-Process -FilePath "npm.cmd" -ArgumentList "run","dev","--","--port","3000" `
    -WorkingDirectory $frontendDir `
    -RedirectStandardOutput (Join-Path $logs "frontend.log") `
    -RedirectStandardError (Join-Path $logs "frontend.err.log") `
    -WindowStyle Hidden -PassThru
  $frontend.Id | Set-Content -Path (Join-Path $logs "frontend.pid") -Encoding utf8
}

Start-Sleep -Seconds 5
try {
  $health = Invoke-RestMethod "http://127.0.0.1:8000/api/health" -TimeoutSec 15
  Write-Host "Backend OK · modello $($health.agent.model) · Supabase $($health.supabase.configured)" -ForegroundColor Green
} catch {
  Write-Host "Backend non risponde. Controlla .logs\backend.err.log" -ForegroundColor Red
}

Write-Host ""
Write-Host "Demo pronta: http://localhost:3000" -ForegroundColor Green
Write-Host "Backend PID: $($backend.Id) · Frontend PID: $($frontend.Id)"
Write-Host "Log: $logs"
Write-Host "Stop: .\scripts\stop.ps1"
Write-Host "Reset demo: pulsante ↺ nell'header oppure python scripts/reset_demo.py"
