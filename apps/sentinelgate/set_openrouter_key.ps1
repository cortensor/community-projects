$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Opening OpenRouter Keys page in your browser..." -ForegroundColor Cyan
Start-Process "https://openrouter.ai/settings/keys"

Write-Host ""
Write-Host "1. Sign in with GitHub on OpenRouter." -ForegroundColor Yellow
Write-Host "2. Click 'Create API Key' -> copy the key (starts with sk-or-v1-...)." -ForegroundColor Yellow
Write-Host ""
$key = Read-Host "Paste your OpenRouter API key here and press Enter"
if ([string]::IsNullOrWhiteSpace($key)) {
    Write-Host "No key entered. Aborting." -ForegroundColor Red
    exit 1
}

$envPath = Join-Path $Root ".env"
@"
OPENROUTER_API_KEY=$($key.Trim())
OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free
"@ | Set-Content -Path $envPath -Encoding UTF8

Write-Host "Saved .env securely (gitignored). Running full automated setup, benchmark & live dashboard..." -ForegroundColor Green
& (Join-Path $Root "start_sentinelgate.ps1")
