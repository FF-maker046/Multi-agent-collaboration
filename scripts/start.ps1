$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$BackendDir = Join-Path $RepoRoot "backend"
$WebDir = Join-Path $RepoRoot "web"
$WebDistIndex = Join-Path $WebDir "dist\index.html"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[MultiAgentCollab] 未检测到虚拟环境，正在创建 Python .venv..." -ForegroundColor Cyan
    $pyExe = $null
    if (Test-Path "D:\Python\python.exe") {
        $pyExe = "D:\Python\python.exe"
    } else {
        $pyCmd = Get-Command python -ErrorAction SilentlyContinue
        if ($pyCmd) { $pyExe = $pyCmd.Source }
    }
    if (-not $pyExe) {
        throw "未找到 Python 3.12+，请先安装 Python。"
    }
    & $pyExe -m venv (Join-Path $RepoRoot ".venv")
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
}

if (-not (Test-Path $WebDistIndex)) {
    Write-Host "[MultiAgentCollab] 正在构建前端界面..." -ForegroundColor Cyan
    Push-Location $WebDir
    if (-not (Test-Path (Join-Path $WebDir "node_modules"))) {
        & npm.cmd install
    }
    & npm.cmd run build
    Pop-Location
}

$Port = if ($env:PARTNER_PORT) { $env:PARTNER_PORT } else { "8765" }

Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host "  多智能体自主协作开发平台 已启动" -ForegroundColor Green
Write-Host "  电脑访问: http://127.0.0.1:$Port" -ForegroundColor Cyan
try {
    $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
        Select-Object -ExpandProperty IPAddress -Unique
    foreach ($ip in $ips) {
        Write-Host "  手机访问 (同 Wi-Fi): http://${ip}:$Port" -ForegroundColor Yellow
    }
} catch {}
Write-Host "========================================" -ForegroundColor Green
Write-Host ""

Push-Location $BackendDir
try {
    & $VenvPython -m uvicorn app.main:app --host 0.0.0.0 --port $Port
} finally {
    Pop-Location
}
