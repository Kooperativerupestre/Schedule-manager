# Schedule Manager

Backend API for organizing appointments across businesses, units, and
workstations.

## Purpose

Schedule Manager is designed to provide a reliable way to schedule
appointments for businesses, units, and workstations, with clearly defined
capabilities and reliable safeguards. The project is backed by tests and
documentation to keep its rules clear, auditable, and easy to analyze.

## What it offers

- Business and unit management, including memberships and ownership.
- Workstations, worker assignments, and weekly availability.
- Workstation availability exceptions and unit holidays.
- Appointment creation, lookup, cancellation, and completion.
- Role-based access rules and scheduling integrity enforced by PostgreSQL.

Holidays prevent appointments from overlapping their periods. Open workstation
exceptions take precedence for the portions they cover. This is a backend API;
its scheduling rules and limitations are described in the documentation below.
To preserve integrity under concurrent requests, it uses PostgreSQL
`TSTZRANGE` periods, GiST exclusion constraints, and transactional locks.

## Code organization

| Area | Code |
| --- | --- |
| Application and router registration | [`src/schedule_manager/main.py`](src/schedule_manager/main.py) |
| Authentication and sessions | [`src/schedule_manager/auth/`](src/schedule_manager/auth/) |
| Businesses, units, and associations | [`src/schedule_manager/business/`](src/schedule_manager/business/), [`src/schedule_manager/unit/`](src/schedule_manager/unit/) |
| Workstations, workers, and appointments | [`src/schedule_manager/workstation/`](src/schedule_manager/workstation/) |
| Persistence and migrations | [`src/schedule_manager/database/`](src/schedule_manager/database/), [`migrations/`](migrations/) |
| Tests | [`tests/`](tests/) |

Domains separate models, repositories, services, schemas, and routers as
needed. This keeps business rules identifiable and makes them easier to test
without mixing responsibilities.

## Documentation

- [Appointments, conflicts, and concurrency](docs/APPOINTMENTS.md)
- [Workstation availability and exceptions](docs/WORKSTATION_AVAILABILITY.md)
- [Unit holidays](docs/HOLIDAYS.md)
- [Conventions and domain rules](docs/CONVENTIONS.md)
- [Database schema snapshot at migration 0000010](docs/DATABASE_SCHEMA.md)

## Technology and local setup

Python 3.14+, FastAPI, async SQLAlchemy, PostgreSQL, Pydantic, and Alembic.
Tests use pytest; Ruff and Pyright are part of the project's quality checks.

With Docker Compose installed:

```bash
cp .env.example .env
docker compose up --build
```

The API is available at `http://localhost:8000`; interactive API docs are at
`http://localhost:8000/docs`, and the health check is at `/health`.

Run the same checks used by CI:

```bash
docker compose run --rm app pytest tests/
docker compose run --rm app ruff check .
docker compose run --rm app pyright
```
