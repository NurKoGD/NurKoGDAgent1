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
$beLog = Join-Path $env:TEMP "nurkgd_backend.log"
$beErr = Join-Path $env:TEMP "nurkgd_backend_err.log"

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
        Write-Host "[X] 依赖安装失败" -ForegroundColor Red
        Read-Host "按回车退出"
        exit 1
    }
} else {
    # 虚拟环境可能是在新增依赖之前创建的；不能只检查目录存在。
    # 用同一个解释器检查关键运行依赖，缺少时补装 requirements.txt。
    & $python -c "import fastapi, openai, keyring" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[2/4] 检测到新增 Python 依赖，正在补装..." -ForegroundColor Green
        & $python -m pip install -r (Join-Path $root "backend\requirements.txt")
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[X] Python 依赖补装失败" -ForegroundColor Red
            Read-Host "按回车退出"
            exit 1
        }
    }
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
        Write-Host "[X] 前端依赖安装失败" -ForegroundColor Red
        Read-Host "按回车退出"
        exit 1
    }
} else {
    Write-Host "[3/4] 前端依赖已就绪" -ForegroundColor DarkGray
}

# --- 演示数据 ---
if (-not (Test-Path (Join-Path $root "data\sample_sales.csv"))) {
    Write-Host "      生成演示数据..." -ForegroundColor DarkGray
    & $python (Join-Path $root "evals\make_sample_data.py")
}

# --- 检查端口，避免"已经在跑"却重复启动 ---
$busy = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host ""
    Write-Host "[!] 端口 8000 已被占用（可能上次的后端还在跑）" -ForegroundColor Yellow
    Write-Host "    如果想重启：先关掉那个进程，或执行下面的命令" -ForegroundColor Yellow
    Write-Host "      Get-NetTCPConnection -LocalPort 8000 -State Listen | ForEach-Object { Stop-Process -Id `$_.OwningProcess -Force }" -ForegroundColor DarkGray
    Write-Host ""
    Read-Host "按回车退出"
    exit 1
}

# --- 启动后端，并**确认真起来了** ---
Write-Host "[4/4] 启动后端 (8000)..." -ForegroundColor Green
$be = Start-Process -FilePath $python `
    -ArgumentList "-m", "uvicorn", "backend.server:app", "--port", "8000" `
    -WorkingDirectory $root `
    -RedirectStandardOutput $beLog -RedirectStandardError $beErr `
    -PassThru -WindowStyle Hidden

# 轮询最多 20 秒，确认后端真的在响应
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    if ($be.HasExited) { break }
    try {
        $r = Invoke-WebRequest "http://127.0.0.1:8000/api/sessions" -TimeoutSec 2 -UseBasicParsing
        if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch { }
}

if (-not $ok) {
    Write-Host ""
    Write-Host "[X] 后端启动失败！把下面的内容发给 Claude。" -ForegroundColor Red
    Write-Host ""
    if ($be.HasExited) {
        Write-Host ("  进程已退出，exit code = {0}" -f $be.ExitCode) -ForegroundColor Red
    } else {
        Write-Host "  进程还在，但 20 秒内没响应请求" -ForegroundColor Red
    }
    Write-Host ""
    Write-Host "  ---- 后端 stdout ----" -ForegroundColor Yellow
    Get-Content $beLog -ErrorAction SilentlyContinue | Select-Object -Last 30
    Write-Host "  ---- 后端 stderr ----" -ForegroundColor Yellow
    Get-Content $beErr -ErrorAction SilentlyContinue | Select-Object -Last 30
    Write-Host ""
    if (-not $be.HasExited) { Stop-Process -Id $be.Id -Force -ErrorAction SilentlyContinue }
    Read-Host "按回车退出"
    exit 1
}

Write-Host "[OK] 后端已就绪   http://127.0.0.1:8000" -ForegroundColor Green
Write-Host ""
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
    if (-not $be.HasExited) {
        Stop-Process -Id $be.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Host ""
    Write-Host "已停止。" -ForegroundColor DarkGray
}
