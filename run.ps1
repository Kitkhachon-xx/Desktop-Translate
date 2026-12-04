# One-command launcher for the Windows PC app. Usage: .\run.cmd   (or double-click run.cmd)
# Reads the server URL and token from ~\.dt-translate\ (url, token); env DT_API_URL / DT_API_TOKEN override.
$ErrorActionPreference = "Stop"
$cfg = Join-Path $HOME ".dt-translate"

function Read-Setting($envName, $file, $hint) {
    $v = [Environment]::GetEnvironmentVariable($envName)
    if (-not $v -and (Test-Path (Join-Path $cfg $file))) { $v = (Get-Content (Join-Path $cfg $file) -Raw).Trim() }
    if (-not $v) { Write-Host "Missing $envName. $hint" -ForegroundColor Red; exit 1 }
    $v
}

$env:DT_API_URL = Read-Setting "DT_API_URL" "url" "Put the Modal server URL in $cfg\url"
$env:DT_API_TOKEN = Read-Setting "DT_API_TOKEN" "token" "Put the API token in $cfg\token"
if (-not $env:DT_GLOSSARY) { $env:DT_GLOSSARY = "pgr" }
# The venv lives outside OneDrive (it locks files in .venv); uv creates it on the first run.
$env:UV_PROJECT_ENVIRONMENT = Join-Path $HOME ".venvs\dt-desktop"
$env:UV_LINK_MODE = "copy"

# A previous instance would keep the hotkeys, so stop it first.
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "-m dt_desktop" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Write-Host "Desktop-Translate: Ctrl+Alt+T crop + translate, Ctrl+Alt+R repeat last crop, Esc hide. Close this window or use the tray icon to quit."
Set-Location (Join-Path $PSScriptRoot "desktop")
uv run python -m dt_desktop
