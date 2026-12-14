# 📦 IT Asset Management System

[![CI](https://github.com/SrikanthBudida/it-asset-management/actions/workflows/ci.yml/badge.svg)](https://github.com/SrikanthBudida/it-asset-management/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

A lightweight, self-hosted ITAM system for small and mid-sized IT teams. It covers the **device inventory**, **employee-to-device assignment with full history**, **warranty tracking**, **software license seats** and a **reporting dashboard**, with an audit log of every change.

> **All people, serial numbers and assets in this repository are fictional demo data.**

![Dashboard (dark)](docs/screenshots/dashboard-dark.png)

<details><summary>Light theme</summary>

![Dashboard (light)](docs/screenshots/dashboard-light.png)
</details>

## ✨ Features

- **Device inventory:** laptops, desktops, monitors and phones, with serial, model, OS, purchase date, cost and warranty. Searchable and filterable, with CSV export.
- **Employee-to-device mapping:** assign and return devices. A database constraint guarantees **one open assignment per device**, and the full assignment history is kept.
- **Lifecycle states:** `in-stock → assigned → repair / retired`. Business rules block invalid moves, such as assigning a device that's in repair or assigning to an inactive employee.
- **Warranty tracking:** expired, and expiring within 90 days (configurable), with the current user shown so replacements can be planned.
- **License management:** seat counts, assignment per employee and over-allocation prevention. Utilisation and **annual cost of unused seats** are calculated automatically.
- **Reporting dashboard:** KPIs, devices by status and by department, employees without a device and total asset value.
- **Audit log:** every create, assign, return and status change is recorded.

## 🏗️ Architecture

```mermaid
flowchart LR
    UI[Dashboard<br/>HTML + Chart.js] --> API[FastAPI<br/>api.py]
    API -->|validated models| SVC[Business rules<br/>service.py]
    SVC --> DB[(SQLite<br/>employees · devices · assignments<br/>licenses · license_seats · audit_log)]
    API --> CSV[CSV export]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the data model and rules.

## 🚀 Quick start

```bash
git clone https://github.com/SrikanthBudida/it-asset-management.git
cd it-asset-management
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m itam.seed                     # 24 demo employees, 40 devices, 6 licenses
uvicorn itam.api:app --reload           # http://127.0.0.1:8000
```

**Docker:** `docker compose up --build -d`, then open http://localhost:8000. Demo data is seeded on first start.

## ⚙️ Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ITAM_DB` | `data/itam.db` | SQLite path |
| `ITAM_LOG_LEVEL` | `INFO` | Logging level |

## 📡 API (selection)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/dashboard` | KPIs and breakdowns |
| `GET` / `POST` | `/api/devices` | List (with `status`, `q` filters) / create |
| `POST` | `/api/devices/{id}/assign` | Assign to employee |
| `POST` | `/api/devices/{id}/return` | Return to stock / repair / retired |
| `GET` | `/api/devices/export.csv` | Inventory export |
| `GET` | `/api/warranty?within_days=90` | Warranty report |
| `GET` / `POST` | `/api/licenses` | Licenses with utilisation |
| `POST` / `DELETE` | `/api/licenses/{id}/seats[/{employee}]` | Assign / release a seat |
| `GET` / `POST` | `/api/employees` | Employees |
| `GET` | `/api/audit` | Audit log |

Business-rule violations return **409** with a readable message. Validation errors return **422**. Missing records return **404**. Full OpenAPI docs are at `/docs`.

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
pytest -v
```

The tests cover the assign/return lifecycle, double-assignment prevention, warranty classification, seat limits, the seeded dashboard, CSV export and the API end to end.

## 📁 Project structure

```text
it-asset-management/
├── itam/
│   ├── api.py        # FastAPI routes + request models
│   ├── service.py    # business rules (single place for all writes)
│   ├── db.py         # schema & constraints
│   ├── seed.py       # fictional demo data
│   └── static/       # dashboard
├── tests/
├── docs/
└── Dockerfile · docker-compose.yml
```

## 🔭 Possible extensions

- Import devices from an **Intune** export (CSV) to reconcile managed vs. recorded assets
- Email warranty digests (see the vendor-renewal-automation project for the mailer)
- Authentication via a reverse proxy (e.g. oauth2-proxy)

## 📄 License

[MIT](LICENSE) © Srikanth Budida
