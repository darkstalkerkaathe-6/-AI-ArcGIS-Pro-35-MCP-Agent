param([string]$ProDir = '')
# Builds the add-in against the ArcGIS Pro installed on this computer (any 3.x):
# the declared desktopVersion and the .NET target follow that Pro, so older 3.x can be adapted by rebuilding.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $ProDir) { $ProDir = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\ESRI\ArcGISPro').InstallDir }
$ProDir = $ProDir.TrimEnd('\')
$runtimeFile = Join-Path $ProDir 'bin\ArcGISPro.runtimeconfig.json'
$runtime = Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json
$tfm = $runtime.runtimeOptions.tfm + '-windows'
$corePath = Join-Path $ProDir 'bin\ArcGIS.Core.dll'
$coreVersion = [Diagnostics.FileVersionInfo]::GetVersionInfo($corePath).FileVersion
$assemblyVersion = [Reflection.AssemblyName]::GetAssemblyName($corePath).Version
if ($assemblyVersion.Major -ne 13) { throw "Only ArcGIS Pro 3.x is supported (ArcGIS.Core $assemblyVersion)." }
$desktopVersion = '3.' + $assemblyVersion.Minor      # ArcGIS.Core 13.x ships with Pro 3.x
Write-Output "Building for ArcGIS Pro $desktopVersion ($tfm) from $ProDir"
dotnet build (Join-Path $root 'native\ProLive.csproj') -c Release "-p:ProDir=$ProDir" "-p:ProTargetFramework=$tfm"
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
$output = Join-Path $root 'artifacts'
New-Item -ItemType Directory -Path $output -Force | Out-Null
# File name kept stable for the installers; the declared version inside follows the installed Pro.
$package = Join-Path $output 'ProLiveBridge-3.6.esriAddinX'
$daml = Join-Path ([IO.Path]::GetTempPath()) ('Config-' + [Guid]::NewGuid().ToString('N') + '.daml')
(Get-Content -LiteralPath (Join-Path $root 'native\Config.daml') -Raw -Encoding UTF8) -replace 'desktopVersion="[0-9.]+"', ('desktopVersion="' + $desktopVersion + '"') | Set-Content -LiteralPath $daml -Encoding UTF8
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stream = [IO.File]::Open($package, [IO.FileMode]::Create)
$archive = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Create)
try {
  [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $daml, 'Config.daml') | Out-Null
  [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, (Join-Path $root ('native\bin\Release\' + $tfm + '\Codex.ProLive.dll')), 'Install/Codex.ProLive.dll') | Out-Null
  [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, (Join-Path $root 'native\Runner\ProLiveRunner.pyt'), 'Install/Runner/ProLiveRunner.pyt') | Out-Null
  foreach ($folder in @('scripts','assets','references')) {
    Get-ChildItem -LiteralPath (Join-Path $root $folder) -File -Recurse | Where-Object { $_.FullName -notmatch '__pycache__' } | ForEach-Object {
      $relative = $_.FullName.Substring($root.Length + 1).Replace('\','/')
      [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$_.FullName,('Install/Companion/' + $relative)) | Out-Null
    }
  }
} finally { $archive.Dispose(); $stream.Dispose(); Remove-Item -LiteralPath $daml -ErrorAction SilentlyContinue }
$report = [ordered]@{
  target_pro = $desktopVersion; runtime = $tfm; reference_core_file_version = $coreVersion
  reference_core_assembly_version = $assemblyVersion.ToString(); package = $package
  sha256 = (Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash
  runtime_validation = 'pending'; built_at_utc = [DateTime]::UtcNow.ToString('o')
}
$report | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $output 'build-report.json')
Write-Output "Packaged: $package"
