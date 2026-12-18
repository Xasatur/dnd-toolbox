$ErrorActionPreference = "Stop"
$extensionRoot = Join-Path (Split-Path -Parent $PSScriptRoot) "integrations\owlbear"
Set-Location -LiteralPath $extensionRoot

if (-not (Test-Path -LiteralPath (Join-Path $extensionRoot "node_modules"))) {
    throw "Node-Abhängigkeiten fehlen. Einmalig im Extension-Ordner 'npm.cmd ci' ausführen."
}

Write-Host "Starte Owlbear-Extension..."
Write-Host "Manifest: http://127.0.0.1:5173/manifest.json"
npm.cmd run dev
