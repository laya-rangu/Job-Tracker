param(
    [string]$Model = "qwen3:8b",
    [switch]$SkipOllamaInstall
)

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

$venvPython = Join-Path $projectRoot ".venv\\Scripts\\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment missing. Run:"
    Write-Host "python -m venv .venv"
    Write-Host ".\\.venv\\Scripts\\python.exe -m pip install --upgrade pip"
    Write-Host ".\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt"
    exit 1
}

if (-not (Test-Path "data\\job_tracker.xlsx")) {
    & $venvPython -m job_tracker_agent init-workbook
}

if (-not $SkipOllamaInstall) {
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:LOCALAPPDATA\\Programs\\Ollama\\ollama.exe")) {
        Write-Host "Installing Ollama with winget..."
        winget install --id Ollama.Ollama --source winget --accept-source-agreements --accept-package-agreements
    }
}

$ollamaCli = $null
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $ollamaCli = "ollama"
} elseif (Test-Path "$env:LOCALAPPDATA\\Programs\\Ollama\\ollama.exe") {
    $ollamaCli = "$env:LOCALAPPDATA\\Programs\\Ollama\\ollama.exe"
}

if (-not $ollamaCli) {
    Write-Host "Ollama is not available yet."
    Write-Host "Close this terminal, reopen PowerShell, and run this script again."
    exit 1
}

Write-Host "Pulling model $Model ..."
& $ollamaCli pull $Model

Write-Host "Running local diagnostics..."
& $venvPython -m job_tracker_agent doctor
