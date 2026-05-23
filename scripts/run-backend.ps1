# PowerShell 启动后端（避免 && 语法错误）
# 若报错 WinError 10013，说明 8000 端口被占用，可改为 --port 8001 或先执行：Get-NetTCPConnection -LocalPort 8000 | Select OwningProcess
Set-Location $PSScriptRoot\..
Set-Location backend

function Invoke-AILoverPython {
    param([string[]]$Args)
    if ($env:AILOVER_PYTHON) {
        & $env:AILOVER_PYTHON @Args
    } elseif (Test-Path "E:\aaaa\Scripts\conda.exe") {
        & "E:\aaaa\Scripts\conda.exe" run -n base python @Args
    } else {
        py -3.11 @Args
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Invoke-AILoverPython @("-m", "pip", "install", "-r", "requirements.txt")
Invoke-AILoverPython @("-m", "alembic", "upgrade", "head")
Invoke-AILoverPython @("-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000")
# 若还没有 data/characters.jsonpip install httpx
