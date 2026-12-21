$ErrorActionPreference = 'Stop'
$hiveRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $hiveRoot
$hivePython = Join-Path $hiveRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $hivePython)) {
    python -m venv (Join-Path $hiveRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Python environment setup failed.' }
}
$hiveRequirements = Join-Path $hiveRoot 'requirements-lock.txt'
if (-not (Test-Path -LiteralPath $hiveRequirements)) { $hiveRequirements = Join-Path $hiveRoot 'requirements.txt' }
& $hivePython -m pip install -r $hiveRequirements
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $hivePython (Join-Path $PSScriptRoot 'install_model.py')
if ($LASTEXITCODE -ne 0) { throw 'Model installation failed. Run Setup HIVE.cmd again to resume.' }
Write-Output 'HIVE is installed. Open Start HIVE.cmd.'
