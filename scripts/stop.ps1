# Hummy — stop the demo on Windows, macOS and Linux (PowerShell 7+)
#
# Windows PowerShell 5.1 and PowerShell 7 are supported on Windows.
# On macOS/Linux run it with PowerShell 7:  pwsh ./scripts/stop.ps1
# If pwsh is not installed on macOS, use:    bash scripts/stop.sh
param(
  [int[]]$Ports = @(3000, 8000),
  [switch]$Force
)

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $PSScriptRoot
$logs = Join-Path $root ".logs"

$isWindowsOS = $true
if (Get-Variable -Name IsWindows -ErrorAction SilentlyContinue) {
  $isWindowsOS = [bool]$IsWindows
} elseif ($env:OS -ne "Windows_NT") {
  $isWindowsOS = $false
}

function Stop-HummyProcess {
  param([int]$ProcessId, [string]$Reason)

  if (-not $ProcessId -or $ProcessId -le 0) { return }
  $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
  if (-not $process) { return }

  Write-Host "  stopping PID $ProcessId ($Reason)..." -ForegroundColor Yellow
  if ($Force -and -not $isWindowsOS) {
    & kill -9 $ProcessId 2>$null
  } elseif ($Force) {
    Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
  } elseif (-not $isWindowsOS) {
    & kill -TERM $ProcessId 2>$null
  } else {
    Stop-Process -Id $ProcessId -ErrorAction SilentlyContinue
  }
}

Write-Host "Hummy demo shutdown" -ForegroundColor Cyan
Write-Host "Platform: $(if ($isWindowsOS) { 'Windows' } else { 'macOS/Linux' })"

# 1. Prefer PIDs written by scripts/dev.ps1 or scripts/dev.sh.
foreach ($name in @("backend", "frontend")) {
  $pidFile = Join-Path $logs "$name.pid"
  if (Test-Path $pidFile) {
    $raw = (Get-Content $pidFile -Raw).Trim()
    $processId = 0
    if ([int]::TryParse($raw, [ref]$processId)) {
      Stop-HummyProcess -ProcessId $processId -Reason "$name pid file"
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
  }
}

# 2. Fallback: whatever is listening on the demo ports.
foreach ($port in $Ports) {
  if ($isWindowsOS) {
    $owners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
      Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($owner in $owners) {
      Stop-HummyProcess -ProcessId ([int]$owner) -Reason "port $port"
    }
  } else {
    $owners = & lsof -ti "tcp:$port" -sTCP:LISTEN 2>$null
    foreach ($owner in $owners) {
      if ($owner) {
        Stop-HummyProcess -ProcessId ([int]$owner) -Reason "port $port"
      }
    }
  }
}

Start-Sleep -Milliseconds 700

# 3. Verify and force leftovers.
$busy = @()
foreach ($port in $Ports) {
  if ($isWindowsOS) {
    $connection = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($connection) { $busy += $port }
  } else {
    $owners = & lsof -ti "tcp:$port" -sTCP:LISTEN 2>$null
    if ($owners) { $busy += $port }
  }
}

if ($busy.Count -gt 0) {
  Write-Host "Ports still listening after TERM: $($busy -join ', ')" -ForegroundColor Yellow
  if (-not $Force) {
    Write-Host "Re-run with -Force to SIGKILL the remaining processes:" -ForegroundColor Yellow
    Write-Host "  ./scripts/stop.ps1 -Force"
    exit 1
  }
  foreach ($port in $busy) {
    if ($isWindowsOS) {
      $owners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
      foreach ($owner in $owners) {
        Stop-Process -Id ([int]$owner) -Force -ErrorAction SilentlyContinue
      }
    } else {
      $owners = & lsof -ti "tcp:$port" -sTCP:LISTEN 2>$null
      foreach ($owner in $owners) {
        if ($owner) { & kill -9 ([int]$owner) 2>$null }
      }
    }
  }
  Start-Sleep -Milliseconds 500
}

$stillBusy = @()
foreach ($port in $Ports) {
  if ($isWindowsOS) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
      $stillBusy += $port
    }
  } else {
    if (& lsof -ti "tcp:$port" -sTCP:LISTEN 2>$null) {
      $stillBusy += $port
    }
  }
}

if ($stillBusy.Count -gt 0) {
  Write-Host "Could not free port(s): $($stillBusy -join ', ')" -ForegroundColor Red
  Write-Host "Check manually with:" -ForegroundColor Red
  if ($isWindowsOS) {
    Write-Host "  Get-NetTCPConnection -State Listen -LocalPort $($Ports -join ',')"
  } else {
    Write-Host "  lsof -nP -iTCP -sTCP:LISTEN | grep -E ':(3000|8000)'"
  }
  exit 1
}

Write-Host "Hummy stopped. Ports $($Ports -join ', ') are free." -ForegroundColor Green
