# Windows setup and troubleshooting

## Requirements

- Python 3.12 or newer from python.org
- PowerShell
- Node.js 20 or newer only when running frontend tests

## First demo setup

Run these commands from the directory containing `backend`, `requirements.txt` and `README.md`:

```powershell
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example servicehub.env
.\.venv\Scripts\python.exe -m backend.cli seed-demo
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open http://127.0.0.1:8000. Keep the terminal open and press Ctrl+C to stop the server. For later
launches, run only `init-db` after installing updated code, followed by the Uvicorn command.

## Empty installation

Use these commands instead of `seed-demo`:

```powershell
.\.venv\Scripts\python.exe -m backend.cli init-db
.\.venv\Scripts\python.exe -m backend.cli create-admin
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

## Preserve an existing database

1. Stop the server.
2. Back up `servicehub.env` and the configured SQLite file. If `-wal` or `-shm` sidecars exist,
   copy them with the database while it is stopped.
3. Keep the backup outside the project directory.
4. Create a fresh `.venv`; do not copy an old virtual environment.
5. Install `requirements.txt` and retain the existing configuration and database.
6. Run `python -m backend.cli init-db` with the new environment.
7. Start Uvicorn.

`init-db` applies Alembic migrations without seeding or replacing records. Do not run demo seed
commands against business data.

## Common errors

| Problem | Resolution |
| ------- | ---------- |
| `py` is not recognized | Install Python from python.org with the launcher, then reopen PowerShell. |
| `.venv\Scripts\python.exe` is missing | Run `py -3 -m venv .venv` in the project directory. |
| PowerShell blocks activation | Activation is optional; use `.\.venv\Scripts\python.exe` directly. |
| Address already in use | Stop the other process or choose another port, such as `--port 8001`. |
| Database initialization message | Run `.\.venv\Scripts\python.exe -m backend.cli init-db`. |
| Login password is unknown | Use `python -m backend.cli reset-password` with the local environment. |
| Styles appear stale | Reload without browser cache after restarting the server. |

If `.env` is an old virtual-environment directory, keep configuration in `servicehub.env` and
create the new environment as `.venv`.
