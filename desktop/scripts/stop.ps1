$ErrorActionPreference = 'Stop'
$hiveRoot = Split-Path -Parent $PSScriptRoot
$hiveUrl = Get-Content -LiteralPath (Join-Path $hiveRoot 'data\dashboard-url.txt') -Raw
$hiveParts = $hiveUrl.Split('#')
$hiveHeaders = @{Authorization = 'Bearer ' + $hiveParts[1]}
Invoke-RestMethod -Uri ($hiveParts[0] + 'api/shutdown') -Method Post -Headers $hiveHeaders -ContentType 'application/json' -Body '{}' | Out-Null
