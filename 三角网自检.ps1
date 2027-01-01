[CmdletBinding()]
param([string]$OutputDirectory, [switch]$Large)
$ErrorActionPreference='Stop'
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$python = Join-Path $homeDir 'mcp\cass11\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw '请先在本机安装 cass11 服务。' }
if (-not $OutputDirectory) {
    $OutputDirectory = Join-Path ([Environment]::GetFolderPath('MyDocuments')) ('CASS11-三角网自检-' + (Get-Date -Format 'yyyyMMdd-HHmmss-ffff'))
}
if (Test-Path -LiteralPath $OutputDirectory) { throw '请指定全新的结果目录。' }
$verify = if ($Large) { Join-Path $PSScriptRoot '验证脚本\check_large.py' } else { Join-Path $PSScriptRoot '验证脚本\check_sjw.py' }
& $python -B -X utf8 -u $verify $OutputDirectory
if ($LASTEXITCODE -ne 0) { throw '三角网自检未完成，请查看上方停止位置和提示。' }
Write-Output '自检结束。结果文件保留供人工复查，原始样例图未改动。'
