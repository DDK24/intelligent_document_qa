# 一键启动：PostgreSQL -> 后端(FastAPI) -> 前端(Vite)
# 端口统一从 intelligent_document_qa\.env 读取：DB_PORT / BACKEND_PORT / FRONTEND_PORT
# 首次使用前请确认 .env 里的 API Key 已填写（也可在网页“模型设置”里配置）

$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBin  = Join-Path $Root "_pg\bin"
$PgData = Join-Path $Root "pgdata"
$Proj   = Join-Path $Root "intelligent_document_qa"
$EnvFile = Join-Path $Proj ".env"

function Get-EnvValue([string]$file, [string]$key, [string]$default) {
    if (-not (Test-Path $file)) { return $default }
    $line = Get-Content $file -Encoding UTF8 | Where-Object { $_ -match "^\s*$key\s*=" } | Select-Object -Last 1
    if ($line) {
        $v = ($line -split "=", 2)[1].Trim().Trim('"').Trim("'")
        if ($v) { return $v }
    }
    return $default
}

$DbPort       = Get-EnvValue $EnvFile "DB_PORT" "5432"
$BackendPort  = Get-EnvValue $EnvFile "BACKEND_PORT" "8000"
$FrontendPort = Get-EnvValue $EnvFile "FRONTEND_PORT" "5173"

# ---------- 1. 数据库 ----------
Write-Host "[1/3] 启动 PostgreSQL ..." -ForegroundColor Cyan
& "$PgBin\pg_isready.exe" -h 127.0.0.1 -p $DbPort -U app -d intelligent_qa *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Host "      数据库已在运行" -ForegroundColor DarkGray
} else {
    Start-Process -FilePath "$PgBin\pg_ctl.exe" `
        -ArgumentList @("-D", "`"$PgData`"", "-l", "`"$PgData\server.log`"", "start") `
        -WindowStyle Hidden
    $ready = $false
    for ($i = 0; $i -lt 25; $i++) {
        Start-Sleep -Milliseconds 800
        & "$PgBin\pg_isready.exe" -h 127.0.0.1 -p $DbPort -U app -d intelligent_qa *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    }
    if ($ready) {
        Write-Host "      数据库已就绪 127.0.0.1:$DbPort" -ForegroundColor DarkGray
    } else {
        Write-Host "      数据库启动失败，请查看 pgdata\server.log" -ForegroundColor Red
    }
}

# ---------- 2. 后端 ----------
Write-Host "[2/3] 启动后端 http://127.0.0.1:$BackendPort ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", `
    "cd '$Proj\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port $BackendPort"

# ---------- 3. 前端 ----------
# 前端端口与代理目标由 frontend\vite.config.ts 从 .env 读取（FRONTEND_PORT / BACKEND_PORT）
Write-Host "[3/3] 启动前端 http://localhost:$FrontendPort ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", `
    "cd '$Proj\frontend'; npm run dev"

Start-Sleep -Seconds 6
Write-Host ""
Write-Host "前端地址 : http://localhost:$FrontendPort" -ForegroundColor Green
Write-Host "接口文档 : http://127.0.0.1:$BackendPort/docs" -ForegroundColor Green
Write-Host "管理员账号请自行创建（不要把口令写进脚本）：" -ForegroundColor Green
Write-Host "  cd intelligent_document_qa\backend; python -m scripts.create_admin --username admin --password <你的口令>" -ForegroundColor DarkGray
Write-Host ""
Write-Host "关闭后端/前端：直接关掉弹出的两个 PowerShell 窗口" -ForegroundColor Yellow
Write-Host "关闭数据库  ：运行 stop.ps1" -ForegroundColor Yellow
