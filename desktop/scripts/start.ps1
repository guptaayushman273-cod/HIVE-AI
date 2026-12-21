$ErrorActionPreference = 'Stop'
$hiveRoot = Split-Path -Parent $PSScriptRoot
$hivePython = Join-Path $hiveRoot '.venv\Scripts\python.exe'
Set-Location -LiteralPath $hiveRoot
$ready = $false
if (Test-Path -LiteralPath $hivePython) {
    & $hivePython -c "import requests, psutil, webview"
    $ready = ($LASTEXITCODE -eq 0)
}
if (-not $ready) {
    Write-Host 'First start: installing the desktop dependencies. Internet access is required.'
    if (-not (Test-Path -LiteralPath $hivePython)) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.13 with Add to PATH enabled and try again.' }
    }
    & $hivePython -m pip install 'requests>=2.32,<3' 'psutil>=6,<8' 'pywebview>=6,<7'
    if ($LASTEXITCODE -ne 0) { throw 'Could not install desktop dependencies. Check the pip error above.' }
}
if (-not (Test-Path -LiteralPath 'runtime\manifest.json')) {
    Write-Host 'For AI responses run desktop\Setup HIVE.cmd, then press Resume in HIVE.'
}
$hiveData = Join-Path $hiveRoot 'data'
New-Item -ItemType Directory -Path $hiveData -Force | Out-Null
$env:HIVE_ROOT = $hiveRoot
# The desktop launcher reuses the local engine and focuses an existing HIVE window.
Start-Process -FilePath $hivePython -ArgumentList '-m','hive.desktop' -WorkingDirectory $hiveRoot -WindowStyle Hidden
