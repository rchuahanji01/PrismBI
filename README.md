<p align="center"><img src="docs/logo.svg" alt="PrismBI" width="320"></p>
<p align="center"><b>Open-source enterprise intelligence. Built for scale.</b></p>

PrismBI is a self-hosted business intelligence and report automation application aimed at banks and finance
teams. Upload a spreadsheet or connect a database, get a multi-page dashboard, and schedule, approve and
deliver Excel, PDF and CSV reports.

> **Project status: early release.** It has automated tests and a working Docker deployment, but it has had no
> independent security or compliance assessment, and has been exercised with tens of thousands of rows, not
> millions. "Built for scale" is the goal, not a measured claim.

![Portfolio dashboard, navy theme](docs/screenshots/bank360-navy.png)

*All screenshots are from the running application using synthetic data.*

## Features

- **Dashboards:** KPI cards with trends, gauges, column, ranked bar, stacked, line, area, pie, donut, treemap,
  waterfall, scatter, pivot matrix and tables. Several pages, filters, click-to-filter, three themes,
  full-screen presentation and browser print/PDF.
- **Three ways to build:** generate from your data, start from a banking template (loans and NPA, deposits,
  transactions), or add visuals by hand with calculated measures such as `SUM(overdue) / SUM(outstanding) * 100`.
- **Data:** CSV and multi-sheet Excel upload, joins between two datasets, SQL reports with parameters.
- **Reporting:** Excel, PDF and CSV export, validation rules, schedules (including cron and time zones),
  maker-checker approval, delivery by email, SFTP or local storage.
- **Security:** roles, per-report access, TOTP two-step login, lockout, read-only SQL enforcement, hash-chained
  audit log.

| Design it from your data | Build from a template |
|---|---|
| ![Automatically designed dashboard](docs/screenshots/auto-dashboard.png) | ![Template builder](docs/screenshots/template-builder.png) |

## Supported data sources

| Source | State |
|---|---|
| PostgreSQL | Tested |
| CSV, Excel (.xlsx, .xlsm) | Tested |
| MySQL | Connector present, **untested** |
| Oracle | Connector present, **untested** |
| Microsoft SQL Server | Connector present, but the image does **not** include Microsoft's ODBC driver; add it yourself |

## Run it with Docker

Needs Docker with Compose v2 and port 80 free.

```bash
git clone https://github.com/rchuahanji01/PrismBI.git
cd PrismBI
docker compose up -d --build --wait
```

Open <http://localhost> and sign in as `admin` / `Admin@BankFlow2026`. **This password is public: change it
under Settings.** (The `BankFlow` name survives in a few internal defaults from the project's earlier name.)
On Windows you can use `start.bat` and `stop.bat`.

The web port listens on this machine only. Before serving others, read [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md):
you must set your own secrets and put TLS in front.

## Try it with sample data

```bash
pip install openpyxl
python scripts/make_sample_data.py --out sample_data
```

Then **Dashboards → From Template**, upload `sample_data/bank_mis_sample.xlsx`, and either choose
**Design dashboard** or the **Bank 360** template.

## Configuration

Copy `.env.example` to `.env` and set what you need. Every variable is described in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Architecture

```mermaid
flowchart LR
  U[Browser] --> N[nginx]
  N --> F[React app]
  N --> A[FastAPI]
  A --> P[(PostgreSQL: app data and uploads)]
  A --> Q[(RabbitMQ)]
  Q --> W[Celery worker]
  S[Scheduler] --> P
  S --> Q
  A -- read-only --> X[(Your databases)]
  W -- read-only --> X
  W --> D[Email / SFTP / files]
```

Details: [architecture](docs/ENTERPRISE_ARCHITECTURE.md), [API](docs/API.md),
[security model](docs/SECURITY_REVIEW.md).

## Local development

```bash
docker compose up -d --build --wait          # database, broker and API

cd backend                                   # Python 3.12
pip install -r requirements.txt ruff
ruff check . && python -m pytest -q          # tests use SQLite; no services needed

cd ../frontend                               # Node 22
npm ci
npm run lint && npm run build
npm run dev                                  # http://localhost:5173
```

The development server proxies API calls as configured in `frontend/vite.config.ts`.

## Limitations

No map visual, drill-down hierarchies, Excel export of a dashboard, workspaces or multi-tenant isolation, single
sign-on, data masking or result caching. A visual reads one dataset. Uploads are limited to 50 MB. See the
[gap analysis](docs/ENTERPRISE_GAP_ANALYSIS.md) and [roadmap](docs/IMPLEMENTATION_ROADMAP.md).

## Contributing and support

[CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [SUPPORT.md](SUPPORT.md) ·
[SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md)

## Licence

[Apache License 2.0](LICENSE).
