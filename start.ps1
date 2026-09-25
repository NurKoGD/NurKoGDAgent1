# 一键启动：后端 + 前端
#
# 用法：在项目根目录执行  .\start.ps1
# 停止：在这个窗口按 Ctrl+C
#
# 注意：本文件必须以「UTF-8 with BOM」保存。
# Windows PowerShell 5.1 读无 BOM 的 UTF-8 文件时会按 GBK 解析，中文会乱码并导致语法错误。

$ErrorActionPreference = "Continue"
$root = $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

Write-Host ""
Write-Host "==== 数据分析 Agent 启动器 ====" -ForegroundColor Cyan
Write-Host ""

# --- 检查 .env ---
if (-not (Test-Path (Join-Path $root ".env"))) {
    Write-Host "[X] 缺少 .env 文件" -ForegroundColor Red
    Write-Host "    请先执行：" -ForegroundColor Yellow
    Write-Host "      Copy-Item .env.example .env" -ForegroundColor Yellow
    Write-Host "    然后用记事本打开 .env，把 sk-your-key-here 换成你的 DeepSeek API Key" -ForegroundColor Yellow
    Read-Host "按回车退出"
    exit 1
}
Write-Host "[1/4] .env 已就绪" -ForegroundColor DarkGray

# --- Python 环境 ---
if (-not (Test-Path $python)) {
    Write-Host "[2/4] 创建虚拟环境并安装依赖（第一次会比较慢）..." -ForegroundColor Green
    python -m venv (Join-Path $root ".venv")
    & $python -m pip install -q --upgrade pip
    & $python -m pip install -r (Join-Path $root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[X] 依赖安装失败，请把上面的报错发给 Claude" -ForegroundColor Red
        Read-Host "按回车退出"
        exit 1
    }
} else {
    Write-Host "[2/4] Python 环境已就绪" -ForegroundColor DarkGray
}

# --- 前端依赖 ---
$nodeModules = Join-Path $root "frontend\node_modules"
if (-not (Test-Path $nodeModules)) {
    Write-Host "[3/4] 安装前端依赖（第一次会比较慢）..." -ForegroundColor Green
    Push-Location (Join-Path $root "frontend")
    npm install
    $npmExit = $LASTEXITCODE
    Pop-Location
    if ($npmExit -ne 0) {
        Write-Host "[X] 前端依赖安装失败，请把上面的报错发给 Claude" -ForegroundColor Red
        Read-Host "按回车退出"
        exit 1
    }
} else {
    Write-Host "[3/4] 前端依赖已就绪" -ForegroundColor DarkGray
}

# --- 演示数据 ---
$sample = Join-Path $root "data\sample_sales.csv"
if (-not (Test-Path $sample)) {
    Write-Host "      生成演示数据..." -ForegroundColor DarkGray
    & $python (Join-Path $root "evals\make_sample_data.py")
}

# --- 启动后端 ---
Write-Host "[4/4] 启动后端 (8000)..." -ForegroundColor Green
Start-Process -FilePath $python `
    -ArgumentList "-m", "uvicorn", "backend.server:app", "--port", "8000" `
    -WorkingDirectory $root `
    -WindowStyle Minimized

Start-Sleep -Seconds 3

Write-Host ""
Write-Host "  后端  http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "  前端  http://localhost:5173   <-- 在浏览器里打开这个" -ForegroundColor Cyan
Write-Host ""
Write-Host "  提示：用 localhost，不要用 127.0.0.1" -ForegroundColor Yellow
Write-Host "  停止：在本窗口按 Ctrl+C" -ForegroundColor DarkGray
Write-Host ""

# --- 启动前端（阻塞，Ctrl+C 退出）---
Push-Location (Join-Path $root "frontend")
try {
    npm run dev
} finally {
    Pop-Location
    # 前端退出时顺手关掉后端
    Get-Process -Name python -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($root) } |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "已停止。" -ForegroundColor DarkGray
}
