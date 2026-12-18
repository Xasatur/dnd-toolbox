$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSCommandPath
$stateDirectory = Join-Path $projectRoot ".battlevision-control"
$stateFile = Join-Path $stateDirectory "services.json"
$logDirectory = Join-Path $stateDirectory "logs"
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
Add-Type -AssemblyName System.Windows.Forms

function Show-Notice([string]$message, [string]$title) {
    [void][System.Windows.Forms.MessageBox]::Show(
        $message,
        $title,
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Information
    )
}

function Read-LocalConfig {
    $config = @{}
    $envFile = Join-Path $projectRoot ".env"
    if (Test-Path -LiteralPath $envFile) {
        foreach ($line in Get-Content -LiteralPath $envFile -Encoding utf8) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                $config[$Matches[1]] = $Matches[2].Trim('"', "'")
            }
        }
    }
    return $config
}

function Stop-TrackedServices($state) {
    foreach ($service in $state.services) {
        $process = Get-Process -Id ([int]$service.pid) -ErrorAction SilentlyContinue
        if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq [long]$service.startedUtcTicks) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        }
    }
    Remove-Item -LiteralPath $stateFile -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 800
}

function Test-Url([string]$url) {
    try {
        $response = Invoke-WebRequest -Uri $url -TimeoutSec 2 -UseBasicParsing
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 300
    } catch {
        return $false
    }
}

if (Test-Path -LiteralPath $stateFile) {
    $state = Get-Content -LiteralPath $stateFile -Raw -Encoding utf8 | ConvertFrom-Json
    Stop-TrackedServices $state
    Show-Notice "DM Toolbox und Owlbear-Extension sind ausgeschaltet." "BattleVision"
    exit 0
}

$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$extensionRoot = Join-Path $projectRoot "integrations\owlbear"
$node = (Get-Command node.exe -ErrorAction SilentlyContinue).Source
if (-not (Test-Path -LiteralPath $python)) { throw "Python-Umgebung nicht gefunden: $python" }
if (-not $node) { throw "Node.js wurde nicht gefunden." }
if (-not (Test-Path -LiteralPath (Join-Path $extensionRoot "node_modules\vite\bin\vite.js"))) {
    throw "Owlbear-Abhängigkeiten fehlen. Einmalig im Ordner integrations\owlbear 'npm.cmd ci' ausführen."
}

$config = Read-LocalConfig
$apiPort = if ($config.TOOLBOX_API_PORT) { [int]$config.TOOLBOX_API_PORT } else { 8000 }
$uiPort = if ($config.TOOLBOX_UI_PORT) { [int]$config.TOOLBOX_UI_PORT } else { 8501 }
$apiHost = if ($config.TOOLBOX_API_HOST) { $config.TOOLBOX_API_HOST } else { "127.0.0.1" }
$apiUrl = if ($config.TOOLBOX_API_URL) { $config.TOOLBOX_API_URL } else { "http://127.0.0.1:$apiPort" }
$urls = @("http://127.0.0.1:$apiPort/docs", "http://127.0.0.1:$uiPort", "http://127.0.0.1:5173/manifest.json")
if ($urls | Where-Object { Test-Url $_ }) {
    Show-Notice "Mindestens ein Ziel-Port wird bereits verwendet. Es wurde nichts gestartet oder beendet.`n`nPrüfe API $apiPort, Toolbox $uiPort und Extension 5173." "BattleVision bereits aktiv"
    exit 1
}

$buildLog = Join-Path $logDirectory "extension-build.log"
Push-Location -LiteralPath $extensionRoot
try {
    & npm.cmd run build *> $buildLog
    if ($LASTEXITCODE -ne 0) { throw "Der Extension-Build ist fehlgeschlagen. Details: $buildLog" }
} finally {
    Pop-Location
}

$env:TOOLBOX_API_URL = $apiUrl
$services = @()
try {
    $apiProcess = Start-Process -FilePath $python -ArgumentList @(
        "-m", "uvicorn", "src.api.app:app", "--host", $apiHost, "--port", "$apiPort"
    ) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDirectory "api.log") `
        -RedirectStandardError (Join-Path $logDirectory "api-error.log")
    $services += [PSCustomObject]@{ name = "api"; pid = $apiProcess.Id; startedUtcTicks = $apiProcess.StartTime.ToUniversalTime().Ticks }

    $uiProcess = Start-Process -FilePath $python -ArgumentList @(
        "-m", "streamlit", "run", "src/ui/ui.py", "--server.port", "$uiPort"
    ) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDirectory "ui.log") `
        -RedirectStandardError (Join-Path $logDirectory "ui-error.log")
    $services += [PSCustomObject]@{ name = "ui"; pid = $uiProcess.Id; startedUtcTicks = $uiProcess.StartTime.ToUniversalTime().Ticks }

    $viteProcess = Start-Process -FilePath $node -ArgumentList @(
        "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--configLoader", "runner"
    ) -WorkingDirectory $extensionRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDirectory "extension.log") `
        -RedirectStandardError (Join-Path $logDirectory "extension-error.log")
    $services += [PSCustomObject]@{ name = "extension"; pid = $viteProcess.Id; startedUtcTicks = $viteProcess.StartTime.ToUniversalTime().Ticks }

    $deadline = (Get-Date).AddSeconds(25)
    do {
        Start-Sleep -Milliseconds 500
        $ready = ($urls | Where-Object { -not (Test-Url $_) }).Count -eq 0
    } while (-not $ready -and (Get-Date) -lt $deadline)
    if (-not $ready) { throw "Nicht alle Dienste antworten. Details stehen in $logDirectory" }

    [PSCustomObject]@{ services = $services } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile -Encoding utf8
    Show-Notice "BattleVision läuft.`n`nToolbox: http://localhost:$uiPort`nAPI: http://127.0.0.1:$apiPort`nOwlbear-Manifest: http://127.0.0.1:5173/manifest.json`n`nKlicke den Desktop-Schalter erneut, um alles auszuschalten." "BattleVision gestartet"
} catch {
    Stop-TrackedServices ([PSCustomObject]@{ services = $services })
    Show-Notice "Start fehlgeschlagen: $($_.Exception.Message)`n`nProtokolle: $logDirectory" "BattleVision-Fehler"
    exit 1
}
