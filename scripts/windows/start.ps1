$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '../..'))
# Windows dosya kilidi aynı anda elle ve görevle başlatmayı da engeller.
New-Item -ItemType Directory -Path 'data' -Force | Out-Null
$Lock = $null
try {
    $Lock = [IO.File]::Open((Join-Path (Get-Location) 'data/server.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    & '.venv/Scripts/python.exe' 'serve.py'
    if ($LASTEXITCODE -ne 0) { throw "Sunucu kapandı: $LASTEXITCODE" }
} finally {
    if ($Lock) { $Lock.Dispose() }
}
