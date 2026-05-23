# Database Setup With Docker on Windows 10

This project now treats PostgreSQL as the default backend database. SQLite is only a local experiment fallback and must be enabled explicitly.

## 1. Prepare environment

Copy `.env.example` to `.env`, then update:

```powershell
DATABASE_URL=postgresql+psycopg://postgres:123456@127.0.0.1:5432/postgres
REDIS_URL=redis://localhost:6379/0
JWT_SECRET=<replace-with-a-long-random-string>
DASHSCOPE_API_KEY=<your-key>
```

## 2. Start infrastructure

```powershell
& 'F:\Docker\App\resources\cli-plugins\docker-compose.exe' up -d postgres redis mongodb
& 'F:\Docker\App\resources\cli-plugins\docker-compose.exe' ps
```

The compose file includes health checks for PostgreSQL, Redis, and MongoDB.
If your normal `docker compose` command works, you can use that instead. On this Windows 10 host, the direct Compose plugin path is the reliable command.

Because PostgreSQL is mapped to host port `5432`, the native Windows PostgreSQL service must be stopped, or the compose port mapping should be changed to another host port such as `5433:5432`.

If an old Docker volume was created with the previous `ailover` user, align it with the local project credentials:

```powershell
docker exec ailover-postgres psql -U ailover -d ailover_db -c "CREATE ROLE postgres WITH LOGIN SUPERUSER PASSWORD '123456';"
```

## 3. Run database migrations

```powershell
.\scripts\run-migrations.ps1
```

This runs `alembic upgrade head` and creates:

- `users`
- `conversations`
- `messages`
- `alembic_version`

## 4. Start backend

```powershell
.\scripts\run-backend.ps1
```

The backend now checks database connectivity on startup. If PostgreSQL is unavailable or the connection string is wrong, startup fails early instead of silently using SQLite.

The PowerShell scripts prefer `E:\aaaa\Scripts\conda.exe run -n base python`, which is Python 3.11.4 on this machine. To use another interpreter, set:

```powershell
$env:AILOVER_PYTHON="python"
```

## 5. Optional SQLite fallback

Only use this for quick experiments:

```powershell
ALLOW_SQLITE=true
DATABASE_URL=sqlite:///./ailover.db
DB_AUTO_CREATE=true
```

Do not use SQLite for performance testing or multi-user runs.

## 6. Useful tuning knobs

| Variable | Default | Meaning |
|---|---:|---|
| `DB_POOL_SIZE` | 5 | Persistent DB connections kept by the app |
| `DB_MAX_OVERFLOW` | 10 | Temporary extra connections under burst load |
| `DB_POOL_RECYCLE_SECONDS` | 1800 | Recycle stale connections |
| `DB_POOL_TIMEOUT_SECONDS` | 30 | Wait time before failing when pool is exhausted |
| `DB_AUTO_CREATE` | false | Whether SQLAlchemy may create tables automatically |
| `ALLOW_SQLITE` | false | Whether SQLite is allowed |
