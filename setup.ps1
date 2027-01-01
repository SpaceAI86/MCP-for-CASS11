[CmdletBinding()]
param([switch]$Install, [switch]$Offline, [switch]$Upgrade)
if ($Install -and $Upgrade) { throw "全新安装和升级不能同时指定。" }
$ErrorActionPreference = 'Stop'
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$destination = Join-Path $homeDir 'mcp\cass11'
$python = Join-Path $destination '.venv\Scripts\python.exe'
$server = Join-Path $destination 'server.py'
$cli = Get-Command codex.exe -ErrorAction SilentlyContinue
if (-not $cli) { $cli = Get-Command codex.cmd -ErrorAction Stop }
if ($Upgrade) {
    if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $server)) {
        throw "没有原安装，请确认 CODEX_HOME 后使用 -Install。"
    }
    if ((Resolve-Path -LiteralPath $destination).Path -eq (Resolve-Path -LiteralPath $PSScriptRoot).Path) {
        throw "升级脚本需要从已解压的交付目录运行。"
    }
    $registration = & $cli.Source mcp get cass11 --json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $registration.transport.command -ne $python -or $registration.transport.args[-1] -ne $server) {
        throw "现有 cass11 使用其他安装路径，已停止升级。"
    }
    Push-Location -LiteralPath $PSScriptRoot
    try {
        & $python -B -X utf8 -m unittest discover -p 'test_*.py'
        if ($LASTEXITCODE -ne 0) { throw "升级前测试失败，原服务未修改。" }
    } finally { Pop-Location }
    $changed = @('tin_io.py','tin_cad.py','tin_console.py','cad_cartography.py','test_tin_io.py','README.md','server.py')
    $sampleFile = Join-Path $destination 'epoch2.sjw'
    if ((Test-Path -LiteralPath $sampleFile) -and (Get-FileHash -LiteralPath $sampleFile).Hash -eq '318c3b10393078b4c768dd36f44069289efb9a094bb48172ece7dba3adea4c34') {
        $changed += 'epoch2.sjw'
    }
    $backupDir = Join-Path $destination ('before-sjw-' + (Get-Date -Format 'yyyyMMdd-HHmmss-ffff'))
    New-Item -ItemType Directory -Path $backupDir | Out-Null
    foreach ($name in $changed) {
        $old = Join-Path $destination $name
        if (Test-Path -LiteralPath $old) { Copy-Item -LiteralPath $old -Destination $backupDir }
    }
    foreach ($name in $changed) {
        $newFile = Join-Path $PSScriptRoot $name
        $installed = Join-Path $destination $name
        Copy-Item -LiteralPath $newFile -Destination $installed
        if ((Get-FileHash -LiteralPath $newFile).Hash -ne (Get-FileHash -LiteralPath $installed).Hash) {
            throw "升级校验失败，备份在 $backupDir"
        }
    }
    Write-Output "已备份升级前文件到 $backupDir"
}
if ($Install) {
    if (Test-Path -LiteralPath $destination) {
        throw "目录已存在，未覆盖。检查现有版本请直接运行 .\setup.ps1"
    }
    $config = Join-Path $homeDir 'config.toml'
    if ((Test-Path -LiteralPath $config) -and (Select-String -LiteralPath $config -Pattern '^\s*\[mcp_servers\.(?:cass11|"cass11")\]' -Quiet)) {
        throw "现有配置中已注册 cass11，未改动。"
    }
    $uv = Get-Command uv.exe -ErrorAction SilentlyContinue
    $extra = @()
    if ($Offline) { $extra = @('--offline') }
    if ($uv) {
        & $uv.Source venv @extra --python 3.12 (Join-Path $destination '.venv')
        if ($LASTEXITCODE -ne 0) { throw "创建 Python 3.12 环境失败。" }
        & $uv.Source pip install @extra --python $python --only-binary :all: -r (Join-Path $PSScriptRoot 'requirements.txt')
    } else {
        if ($Offline) { throw "离线模式需要 uv 和本机已缓存的依赖。" }
        $pyLauncher = Get-Command py.exe -ErrorAction Stop
        & $pyLauncher.Source -3.12 -m venv (Join-Path $destination '.venv')
        if ($LASTEXITCODE -ne 0) { throw "请先安装 64 位 Python 3.12。" }
        & $python -m pip install --only-binary :all: -r (Join-Path $PSScriptRoot 'requirements.txt')
    }
    if ($LASTEXITCODE -ne 0) { throw "依赖安装未完成，尚未注册服务。" }
    foreach ($file in Get-ChildItem -LiteralPath $PSScriptRoot -File) {
        if ($file.Extension -in '.py','.sjw','.dat','.dwg','.json','.txt','.md') {
            Copy-Item -LiteralPath $file.FullName -Destination $destination
        }
    }
}
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $server)) {
    throw "未找到本地程序。全新安装请运行 .\setup.ps1 -Install"
}
Push-Location -LiteralPath $destination
try {
    & $python -B -X utf8 -m unittest discover -p 'test_*.py'
    if ($LASTEXITCODE -ne 0) { throw "计算测试失败，停止。" }
    & $python -X utf8 -c "import asyncio, server; items=asyncio.run(server.mcp.list_tools()); assert len(items)==26; print('MCP tools:',len(items))"
    if ($LASTEXITCODE -ne 0) { throw "服务工具检查失败。" }
} finally { Pop-Location }
if ($Install) {
    if (Test-Path -LiteralPath $config) {
        $backup = $config + '.before-cass11-' + (Get-Date -Format 'yyyyMMdd-HHmmss-ffff') + '.bak'
        Copy-Item -LiteralPath $config -Destination $backup
    }
    & $cli.Source mcp add cass11 -- $python -X utf8 $server
    if ($LASTEXITCODE -ne 0) { throw "Codex 注册失败，已保留本地服务程序。" }
    $source = [IO.File]::ReadAllText($config)
    $tag = '[mcp_servers.cass11]'
    if ($source.Contains($tag)) {
        $newText = $source.Replace($tag, $tag + [Environment]::NewLine + 'startup_timeout_sec = 30' + [Environment]::NewLine + 'tool_timeout_sec = 900')
        if ([IO.File]::ReadAllText($config) -eq $source) {
            [IO.File]::WriteAllText($config,$newText,[Text.UTF8Encoding]::new($false))
        }
    }
}
& $cli.Source mcp get cass11
if ($LASTEXITCODE -ne 0) { throw "Codex 未找到 cass11。" }
Write-Output '本地程序和注册检查通过。请在新会话中调用 list_drawings 和 status。已有 DWG 文件可直接先用 inspect_drawing_tin 检查。'


