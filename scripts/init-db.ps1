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

Invoke-AILoverPython @("-m", "alembic", "upgrade", "head")
Invoke-AILoverPython @("-c", "from app.models.base import ensure_database_ready; ensure_database_ready(); print('Database OK')")
