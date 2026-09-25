# 一键启动：后端 + 前端
#
# 用法：在项目根目录执行  .\start.ps1
# 停止：在这个窗口按 Ctrl+C

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

Write-Host ""
Write-Host "=== 数据分析 Agent 启动器 ===" -ForegroundColor Cyan
Write-Host ""

# ── 检查 .env ──────────────────────────────────────────────
if (-not (Test-Path "$root\.env")) {
    Write-Host "❌ 缺少 .env 文件" -ForegroundColor Red
    Write-Host "   请先执行：" -ForegroundColor Yellow
    Write-Host "   Copy-Item .env.example .env" -ForegroundColor Yellow
    Write-Host "   然后用记事本打开 .env，把 sk-your-key-here 换成你的 DeepSeek API Key" -ForegroundColor Yellow
    exit 1
}

# ── 准备 Python 环境 ───────────────────────────────────────
if (-not (Test-Path "$root\.venv\Scripts\python.exe")) {
    Write-Host "[1/3] 创建虚拟环境..." -ForegroundColor Green
    python -m venv "$root\.venv"
    & "$root\.venv\Scripts\python.exe" -m pip install -q --upgrade pip
    & "$root\.venv\Scripts\python.exe" -m pip install -q -r "$root\backend\requirements.txt"
} else {
    Write-Host "[1/3] Python 环境已就绪" -ForegroundColor DarkGray
}

# ── 准备前端依赖 ───────────────────────────────────────────
if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "[2/3] 安装前端依赖（第一次会比较慢）..." -ForegroundColor Green
    Push-Location "$root\frontend"
    npm install --silent
    Pop-Location
} else {
    Write-Host "[2/3] 前端依赖已就绪" -ForegroundColor DarkGray
}

# ── 生成演示数据 ───────────────────────────────────────────
if (-not (Test-Path "$root\data\sample_sales.csv")) {
    Write-Host "      生成演示数据..." -ForegroundColor DarkGray
    & "$root\.venv\Scripts\python.exe" "$root\evals\make_sample_data.py"
}

# ── 启动 ───────────────────────────────────────────────────
Write-Host "[3/3] 启动服务..." -ForegroundColor Green
Write-Host ""

Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "backend.server:app", "--port", "8000" `
    -WorkingDirectory $root `
    -WindowStyle Minimized

Start-Sleep -Seconds 2

Write-Host "  后端  http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "  前端  http://localhost:5173   ← 在浏览器里打开这个" -ForegroundColor Cyan
Write-Host ""
Write-Host "  ⚠️  用 localhost，不要用 127.0.0.1（vite 绑的是 IPv6）" -ForegroundColor Yellow
Write-Host "  停止：在本窗口按 Ctrl+C" -ForegroundColor DarkGray
Write-Host ""

Push-Location "$root\frontend"
try {
    npm run dev
} finally {
    Pop-Location
    # 前端退出时顺手把后端也关掉
    Get-Process python -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -like "*$root*" } |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "已停止。" -ForegroundColor DarkGray
}
