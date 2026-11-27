# ServiceHub

[![Live Demo](https://img.shields.io/badge/Live_Demo-Visit_ServiceHub-737C60?style=for-the-badge)](https://servicehub-production-31b2759f.up.railway.app/)
[![License](https://img.shields.io/badge/License-MIT-1A1A1A?style=for-the-badge)](LICENSE)
[![Explore CRM](https://img.shields.io/badge/Explore_CRM-Read--only_Demo-1A1A1A?style=for-the-badge)](https://servicehub-production-31b2759f.up.railway.app/login)

Click **Explore demo** on the sign-in page to explore the staff workspace without a password. The demo provides read-only access to fictional workshop data.

A full-stack web application for managing an electronics repair shop, from the first customer request to the final invoice.

ServiceHub brings repair orders, customer records, spare parts and workshop finances into a single staff workspace. Customers can browse services, submit a repair request and check its progress through a private tracking link.

This is a portfolio project. An optional demo dataset provides fictional customers, employees, repair orders and financial records for local exploration.

## Features

| Area | Capabilities |
| --- | --- |
| Public website | Service catalogue, repair requests and private repair tracking |
| Repair management | Assignment to technicians, status transitions and internal notes |
| Customer records | Contact details and repair history |
| Inventory | Parts, suppliers, stock movements, reservations, usage and returns |
| Finances | Payments, expenses, discounts, taxes and PDF invoices |
| Staff workspace | Repair activity, database-driven dashboards and role-based access |

## Screenshots

### Public website

![Public website](docs/screenshots/homepage.png)

### Staff dashboard

![Staff dashboard](docs/screenshots/dashboard.png)

### Repair management

![Repair management](docs/screenshots/repairs.png)

### Inventory and finances

| Inventory | Finances |
| :---: | :---: |
| ![Inventory](docs/screenshots/inventory.png) | ![Finances](docs/screenshots/finances.png) |


## Tech stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.12+, FastAPI, SQLAlchemy |
| Database | SQLite, Alembic migrations |
| Frontend | HTML, CSS, vanilla JavaScript |
| Security | Argon2id, server-side sessions, CSRF protection, access control |
| Documents | ReportLab |
| Testing | Pytest, Ruff, Node.js and jsdom |

## Run locally

Python 3.12 or newer is required. Node.js 20 or newer is needed only for frontend tests.

Clone the repository first:

```bash
git clone https://github.com/Teftendo/ServiceHub.git
cd ServiceHub
```

### Windows

Open PowerShell in the project directory and run:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example servicehub.env
.\.venv\Scripts\python.exe -m backend.cli seed-demo
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

`seed-demo` asks for a local password and creates the fictional dataset. Open
http://127.0.0.1:8000 and sign in at `/login` with one of these accounts:

| Email               | Role          |
| ------------------- | ------------- |
| `admin@example.com` | Administrator |
| `jamie@example.com` | Technician    |
| `sam@example.com`   | Technician    |

There is no preset password. The password you enter is hashed and is not written to a file.
After the first setup, start the application with only the final Uvicorn command. Stop it with
Ctrl+C. See [Windows setup and troubleshooting](docs/WINDOWS.md) for a clean installation,
database preservation and common launch errors.

### Linux

From the project directory, run:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example servicehub.env
.venv/bin/python -m backend.cli seed-demo
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open http://127.0.0.1:8000. The demo seed asks for the local password used by the accounts
listed above. Stop the server with Ctrl+C.

### Empty database setup

For an empty installation, replace `seed-demo` with:

```powershell
.\.venv\Scripts\python.exe -m backend.cli init-db
.\.venv\Scripts\python.exe -m backend.cli create-admin
```

`create-admin` creates only the first administrator. Services, employees and workshop settings
can then be managed from the authenticated workspace. Demo seeding is explicit and never runs
at application startup.

To add a password-prompted read-only account to a seeded demonstration database, run:

```powershell
.\.venv\Scripts\python.exe -m backend.cli create-viewer
```

The command accepts only an `example.com` address and refuses non-demo databases. It never stores
the entered password outside the account's Argon2id hash.

## Configuration

Configuration is read from process environment variables, then `servicehub.env`, then `.env`.
Relative database paths are resolved from the project root.

| Setting                    | Default                          | Purpose                                      |
| -------------------------- | -------------------------------- | -------------------------------------------- |
| `SERVICEHUB_DATABASE_URL`  | `sqlite:///./data/servicehub.db` | Local SQLite database                        |
| `SERVICEHUB_COOKIE_SECURE` | `false`                          | Require HTTPS for the employee session cookie |
| `SERVICEHUB_SESSION_HOURS` | `12`                             | Fixed employee session lifetime              |
| `SERVICEHUB_ALLOWED_HOSTS` | Localhost addresses              | Accepted HTTP hostnames                      |
| `SERVICEHUB_LOGIN_LIMIT`   | `10`                             | Login attempts per five-minute window        |
| `SERVICEHUB_REQUEST_LIMIT` | `10`                             | Public requests per ten-minute window        |

Do not commit `servicehub.env`, local database files or virtual environments. The included
`.gitignore` excludes them.

## Business rules

- Public visitors browse active services, submit a repair request and receive a private tracking
  link stored in the URL fragment.
- Administrators manage customers, repairs, employees, services, inventory, suppliers and
  financial records.
- Technicians can access only repairs assigned to them.
- Repair statuses follow server-validated transitions. Internal notes and comments never appear
  in public tracking.
- Stock reservations, usage, releases, returns and adjustments are transactional and protected
  against negative balances and duplicate commands.
- Invoice totals, discounts and taxes are calculated on the server from frozen line and contact
  snapshots. Payments and corrections are append-only records.

All money is stored as integer cents.

## Database maintenance

Apply pending migrations before starting code against an existing database:

```powershell
.\.venv\Scripts\python.exe -m backend.cli init-db
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

The application does not call `create_all()` or reset data. Migrations `0001_initial`,
`0002_operations`, `0003_inventory` and `0004_finance` preserve the supported existing records.
Back up the stopped SQLite database together with any adjacent `-wal` and `-shm` files before
applying migrations. Restore the backup instead of using Alembic downgrade as a recovery method.

Optional seed commands for an existing fictional demo refuse non-demo or nonempty target data:

```powershell
.\.venv\Scripts\python.exe -m backend.cli seed-inventory
.\.venv\Scripts\python.exe -m backend.cli seed-finance
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
```

Frontend tests require Node.js 20 or newer:

```powershell
npm ci
npm test
```

Tests use temporary databases and do not modify `data/servicehub.db`.

## Project structure

```text
backend/      API, models, repositories and business services
frontend/     Public pages, staff interface and local assets
migrations/   Alembic schema revisions
scripts/      Explicit fictional data seed modules
tests/        Backend, migration and browser-DOM regression tests
docs/         Architecture, inventory, finance and Windows notes
```

Security controls and deployment boundaries are documented in [SECURITY.md](SECURITY.md).
Business rules are documented in [Architecture](docs/ARCHITECTURE.md),
[Inventory operations](docs/INVENTORY.md) and [Financial rules](docs/FINANCES.md).

The public workshop photograph is attributed in
[PHOTO-CREDITS.md](frontend/assets/PHOTO-CREDITS.md). Bundled fonts include their original OFL
license files.

## Project scope

The finance module records workshop payments and expenses; it does not process payments or provide certified accounting. SQLite deployment is intended for a single application instance. Public tracking links should be kept private by their recipients.

See [SECURITY.md](SECURITY.md) before deploying outside a local environment.

## License

ServiceHub is licensed under the [MIT License](LICENSE).

Third-party fonts and photographs are subject to their respective licenses.

## Optional Explore demo login

Create a viewer with `python -m backend.cli create-viewer` in a fictional seeded database.
Set `SERVICEHUB_DEMO_VIEWER_EMAIL=viewer@example.com` to that account and
`SERVICEHUB_DEMO_LOGIN_ENABLED=true` to show Explore demo. It is disabled by default.
Only active viewer accounts in a database marked `is_demo` can use this passwordless entry.
No password is sent to the browser. Same-origin JSON checks and the normal login rate limit apply.
Disable the setting to stop new demo logins; disable the viewer account to revoke existing access.

Back up the persistent SQLite volume before upgrading. Migrations rebuild SQLite tables with
foreign key actions disabled on their dedicated connection, validate references before committing,
and restore enforcement afterwards. Previously lost references require restoring a backup.
On Railway run migrations in the start command, where the volume is mounted, not pre-deploy.

### Railway update procedure

Use this procedure only after the preservation tests pass. If the faulty migration has already
run, restore a backup with the earlier application revision first: this fix cannot reconstruct
references that have already been erased.

1. Back up the current persistent volume before pushing code that triggers deployment.
   Keep the existing SQLite path and mount path; do not replace the database with a local file.
2. Use the existing build configuration. Set the start command to:
   `sh -c 'python -m backend.cli init-db && exec python -m uvicorn backend.main:app --host 0.0.0.0 --port "$PORT"'`.
   Do not put SQLite migrations in Railway Pre-deploy: that container has no mounted volume.
3. Keep `SERVICEHUB_DATABASE_URL` pointing to the existing volume file, set
   `SERVICEHUB_COOKIE_SECURE=true`, and set `SERVICEHUB_ALLOWED_HOSTS` to the JSON list of your
   actual public hostname(s). Keep `SERVICEHUB_DEMO_LOGIN_ENABLED=false` during provisioning.
4. Deploy the reviewed commit. Verify `/api/v1/health`, the migration logs and existing records,
   including repair assignments, comment authors, financial actors and session preservation.
5. Open `railway ssh` for the intended project, environment and service. In its project directory
   run `python -m backend.cli create-viewer`. Enter `viewer@example.com`, a display name and a
   new private password interactively. This requires an existing fictional seeded database;
   do not mark a real database as demo or reseed it to bypass the restriction.
6. Set `SERVICEHUB_DEMO_VIEWER_EMAIL=viewer@example.com`, then
   `SERVICEHUB_DEMO_LOGIN_ENABLED=true`, and apply the variable changes/redeploy.
7. In a private browser session check Explore demo, the viewer role, all read views and PDF,
   rejected writes/password changes and logout. Check normal administrator and technician login.
   To stop new demo logins set the flag to false. Disable the viewer account to revoke its access.

Railway references: https://docs.railway.com/volumes/backups,
https://docs.railway.com/deployments/pre-deploy-command, https://docs.railway.com/cli/ssh.
