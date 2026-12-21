# 停止 PostgreSQL 数据库服务（后端/前端请直接关闭对应窗口）

$Root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBin  = Join-Path $Root "_pg\bin"
$PgData = Join-Path $Root "pgdata"

Write-Host "正在停止 PostgreSQL ..." -ForegroundColor Cyan
& "$PgBin\pg_ctl.exe" -D $PgData -m fast stop
