$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
# Bakım süreci scheduler veya WhatsApp oturumu başlatmaz.
$env:SCHEDULER_ENABLED = 'false'
$env:WHATSAPP_AUTO_CONNECT = 'false'
& '.venv/Scripts/python.exe' '-m' 'flask' '--app' 'run:app' 'db-tools' 'backup'
if ($LASTEXITCODE -ne 0) { throw "Yedek alınamadı: $LASTEXITCODE" }
