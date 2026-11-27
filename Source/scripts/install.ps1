$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$package = Join-Path $root 'artifacts\ProLiveBridge-3.6.esriAddinX'
if (-not (Test-Path -LiteralPath $package)) { throw 'Build the package first.' }
$destFolder = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'ArcGIS\AddIns\ArcGISPro'
New-Item -ItemType Directory -Path $destFolder -Force | Out-Null
$dest = Join-Path $destFolder 'ProLiveBridge-3.6.esriAddinX'
if (Test-Path -LiteralPath $dest) {
  Copy-Item -LiteralPath $dest -Destination ($dest + '.before-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.bak')
}
Copy-Item -LiteralPath $package -Destination $dest
if ((Get-FileHash -LiteralPath $dest).Hash -ne (Get-FileHash -LiteralPath $package).Hash) { throw 'Installed package hash mismatch.' }
Write-Output "Installed: $dest"
foreach ($key in @('HKLM:\SOFTWARE\ESRI\ArcGISPro\Settings','HKCU:\SOFTWARE\ESRI\ArcGISPro\Settings')) {
  $value = Get-ItemProperty -LiteralPath $key -Name BlockAddIns -ErrorAction SilentlyContinue
  if ($null -ne $value -and $value.BlockAddIns -ne 0) {
    Write-Warning "Existing Pro add-in security may prevent this unsigned local build from loading: $key BlockAddIns=$($value.BlockAddIns). Settings were not changed."
  }
}
Write-Output 'Restart ArcGIS Pro to load. No Python-window startup command is required.'
