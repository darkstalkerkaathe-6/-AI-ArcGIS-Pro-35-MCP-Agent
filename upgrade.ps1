param([string]$AddInDir = '')

$ErrorActionPreference = 'Stop'
if (Get-Process ArcGISPro -ErrorAction SilentlyContinue) {
    throw '请保存工程并退出 ArcGIS Pro 后重新运行。'
}
$pro = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\ESRI\ArcGISPro'
if ($pro.Version -notmatch '^3\.7(?:\.|$)') {
    throw '此安装包为 ArcGIS Pro 3.7 构建。'
}
if (-not $AddInDir) {
    $AddInDir = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'ArcGIS\AddIns\ArcGISPro'
}
$skill = Join-Path $env:USERPROFILE '.codex\skills\automatic-arcgis-pro'
if ((Test-Path -LiteralPath $skill) -and (Get-Item -LiteralPath $skill -Force).LinkType) {
    throw 'Codex 技能目录是链接。请将 Source 中的修改合并到链接所指的源码。'
}
$packageName = 'ProLiveBridge-3.6.esriAddinX'
$package = Join-Path $PSScriptRoot $packageName
$source = Join-Path $PSScriptRoot 'Source'
$skillFiles = @('SKILL.md', 'scripts\chat_service.py', 'scripts\coverage_analysis.py',
                'scripts\coverage_report.py', 'scripts\coverage_report.R','scripts\population_workflow.py','scripts\selftest.py','scripts\vector_workflows.py','scripts\agent_call.py','scripts\server.py','references\vector-workflows.md')
foreach ($file in $skillFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $source $file))) { throw "缺少文件：$file" }
}
if (-not (Test-Path -LiteralPath $package)) { throw "缺少加载项：$package" }
$stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
$backup = Join-Path $env:LOCALAPPDATA "AutomaticArcGISPro\upgrade-backup\$stamp"
New-Item -ItemType Directory -Path $backup -Force | Out-Null
$target = Join-Path $AddInDir $packageName
if (Test-Path -LiteralPath $target) {
    Copy-Item -LiteralPath $target -Destination (Join-Path $backup $packageName)
}
foreach ($file in $skillFiles) {
    $old = Join-Path $skill $file
    if (Test-Path -LiteralPath $old) {
        $copy = Join-Path (Join-Path $backup 'skill') $file
        New-Item -ItemType Directory -Path (Split-Path -Parent $copy) -Force | Out-Null
        Copy-Item -LiteralPath $old -Destination $copy
    }
}
New-Item -ItemType Directory -Path $AddInDir,(Join-Path $skill 'scripts') -Force | Out-Null
if (-not (Test-Path -LiteralPath (Join-Path $skill 'scripts\agent_call.py'))) {
    foreach ($part in @('scripts','assets','references')) {
        Copy-Item -LiteralPath (Join-Path $source $part) -Destination $skill -Recurse -Force
    }
}
foreach ($file in $skillFiles) {
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination (Join-Path $skill $file) -Force
}
Copy-Item -LiteralPath $package -Destination $target -Force
Write-Host "已升级 ArcGIS Pro 加载项和 Codex 技能。"
Write-Host "加载项：$target"
Write-Host "备份：$backup"
Write-Host "请重新打开 ArcGIS Pro 和测试工程，在加载项中查看连接状态。"


