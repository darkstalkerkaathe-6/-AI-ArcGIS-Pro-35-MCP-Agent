param([string]$LibraryRoot='')
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$configDir=Join-Path $env:LOCALAPPDATA 'AutomaticArcGISPro'
New-Item -ItemType Directory -Path $configDir -Force | Out-Null
$configPath=Join-Path $configDir 'settings.json'
if(Test-Path -LiteralPath $configPath){$config=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json}
else {$config=[PSCustomObject]@{LibraryRoot='';OutputRoot=''}}
if($LibraryRoot){if(-not(Test-Path -LiteralPath $LibraryRoot -PathType Container)){throw 'Library root not found'};$config.LibraryRoot=(Resolve-Path -LiteralPath $LibraryRoot).Path}
$config | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8
& (Join-Path $PSScriptRoot 'install.ps1')
Write-Output 'Installed. Save your project, restart Pro; Add-In > 连接状态 shows the connected AIs, progress and the log.'
