$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Projektumgebung fehlt: $python"
}

Write-Host "Starte DM Toolbox..."
Write-Host "Oberfläche: http://localhost:8502"
Write-Host "API:        http://127.0.0.1:8000/docs"
& $python run.py
