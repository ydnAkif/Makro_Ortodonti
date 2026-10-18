# Windows PowerShell 5.1 / PowerShell 7. Proje yolunda boşluk desteklenir.
$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Komut başarısız: $Exe ($LASTEXITCODE)" }
}
if (!(Test-Path '.venv/Scripts/python.exe')) {
    Invoke-Checked -Exe 'py' -Arguments @('-3.13', '-m', 'venv', '.venv')
}
$Python = Join-Path (Get-Location) '.venv/Scripts/python.exe'
Invoke-Checked -Exe $Python -Arguments @('-m', 'pip', 'install', '-r', 'requirements.txt')
if (!(Test-Path '.env')) {
    # Her anahtar ayrı üretilir; mevcut anahtarlar hiçbir zaman değiştirilmez.
    $Secret = & $Python -c 'import secrets; print(secrets.token_urlsafe(48))'
    if ($LASTEXITCODE -ne 0) { throw 'SECRET_KEY üretilemedi' }
    $Encryption = & $Python -c 'import secrets; print(secrets.token_urlsafe(48))'
    if ($LASTEXITCODE -ne 0) { throw 'ENCRYPTION_KEY üretilemedi' }
    $Template = [IO.File]::ReadAllText((Join-Path (Get-Location) '.env.example'))
    $Template = $Template.Replace('SECRET_KEY=replace-with-a-long-random-secret', "SECRET_KEY=$Secret")
    $Template = $Template.Replace('ENCRYPTION_KEY=replace-with-a-long-random-secret', "ENCRYPTION_KEY=$Encryption")
    [IO.File]::WriteAllText((Join-Path (Get-Location) '.env'), $Template, (New-Object Text.UTF8Encoding($false)))
}
Write-Host 'Kurulum hazır. Yeni kurulumda db upgrade ve db-tools seed komutlarını WINDOWS.md sırasıyla çalıştırın.'
Write-Host 'Mevcut veritabanı ve .env korunmuştur. Görev kaydı: ./scripts/windows/register-tasks.ps1'
