$ErrorActionPreference = 'Stop'
$hiveRoot = Split-Path -Parent $PSScriptRoot
$hivePython = Join-Path $hiveRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $hivePython)) { throw 'Run Setup HIVE.cmd first to install HIVE.' }
$hiveData = Join-Path $hiveRoot 'data'
New-Item -ItemType Directory -Path $hiveData -Force | Out-Null
$env:HIVE_ROOT = $hiveRoot
# The desktop launcher reuses the local engine and focuses an existing HIVE window.
Start-Process -FilePath $hivePython -ArgumentList '-m','hive.desktop' -WorkingDirectory $hiveRoot -WindowStyle Hidden
