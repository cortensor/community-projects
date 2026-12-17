$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = Join-Path (Split-Path -Parent $Root) ".venv\Scripts\python.exe"

Write-Host "=== [1/4] Auto-configuring best available OpenMinion 0.1 provider ===" -ForegroundColor Cyan
& $Py (Join-Path $Root "auto_setup.py")

$env:OPENMINION_HOME = Join-Path $Root ".sentinelgate_data\openminion_home"
$env:OPENMINION_DATA_ROOT = Join-Path $env:OPENMINION_HOME ".openminion"
$env:SENTINELGATE_CONFIG = Join-Path $env:OPENMINION_HOME "config.json"

Write-Host "=== [2/4] Running Pytest verification suite ===" -ForegroundColor Cyan
& $Py -m pytest (Join-Path $Root "tests") -v

Write-Host "=== [3/4] Running OpenMinion 0.1 Diagnostics & Eval Benchmark ===" -ForegroundColor Cyan
& $Py (Join-Path $Root "eval_benchmark.py") --config $env:SENTINELGATE_CONFIG

Write-Host "=== [4/4] Launching SentinelGate Live Web UI on http://127.0.0.1:8080 ===" -ForegroundColor Green
& $Py (Join-Path $Root "cli.py") serve --host 127.0.0.1 --port 8080
