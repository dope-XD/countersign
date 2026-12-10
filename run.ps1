# Start Countersign: builds the web app if needed, then runs the engine on :8000.
#   .\run.ps1                 normal
#   .\run.ps1 -Eval           also allow the IndiaCall simulator to fix challenges
#   .\run.ps1 -Dummy          skip model loading (UI work without a GPU)
param([switch]$Eval, [switch]$Dummy, [int]$Port = 8000)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "No .venv yet. See docs/RUNBOOK.md (Setup)." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path "web\dist\index.html")) {
    Write-Host "Building web app..."
    Push-Location web; npm install; npm run build; Pop-Location
}
if ($Eval) { $env:COUNTERSIGN_EVAL = "1" }
if ($Dummy) { $env:COUNTERSIGN_S1 = "dummy"; $env:COUNTERSIGN_S2 = "0"; $env:COUNTERSIGN_ASR = "tiny" }

# The judge: its own process in .venv-llm (requirements-llm.txt), about 3.5 GB of GPU memory, ready ~20 s after start.
# The engine works without it; calls just carry no `llm` verdict until it answers.
$judge = $null
if ($NoJudge -or $Dummy) {
    $env:COUNTERSIGN_JUDGE = "off"
} elseif ((Test-Path ".venv-llm\Scripts\python.exe") -and (Test-Path "models\llm\judge-qwen3.5-4b\adapter_config.json")) {
    New-Item -ItemType Directory -Force data\logs | Out-Null
    $judge = Start-Process .venv-llm\Scripts\python.exe -ArgumentList "-m", "ml.judge_serve" -PassThru -WindowStyle Hidden -WorkingDirectory $PSScriptRoot `
        -RedirectStandardOutput data\logs\judge.out.log -RedirectStandardError data\logs\judge.err.log
    Write-Host "Judge starting (pid $($judge.Id)), log in data\logs\judge.*.log"
} else {
    Write-Host "No judge: needs .venv-llm and models\llm\judge-qwen3.5-4b (docs/RUNBOOK.md)." -ForegroundColor Yellow
}

Write-Host "Countersign on http://localhost:$Port  (demo panel: /demo)" -ForegroundColor Cyan
try {
    & .venv\Scripts\python.exe -m uvicorn engine.app:app --host 0.0.0.0 --port $Port --ws-max-size 1048576
} finally {
    if ($judge) { Stop-Process -Id $judge.Id -ErrorAction SilentlyContinue }
}
