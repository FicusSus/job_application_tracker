# Job Application Tracker API

A production-style REST API for keeping track of a job search: applications, companies,
notes, status changes and hiring-funnel statistics. Built with FastAPI, async SQLAlchemy 2.x
and PostgreSQL, secured with JWT, covered by an integration test suite and shipped with
Docker Compose.

![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)

## Contents

- [Features](#features)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Database](#database)
- [Quick start (Docker Compose)](#quick-start-docker-compose)
- [Local development](#local-development)
- [Environment variables](#environment-variables)
- [Running tests](#running-tests)
- [API reference](#api-reference)
- [Example requests](#example-requests)
- [Design decisions](#design-decisions)

## Features

- **Authentication**: registration, login, logout, logout from all devices. Argon2 password
  hashing. Short-lived JWT access tokens and rotating refresh tokens with reuse detection.
- **Job applications**: create, read, update, delete. Search by company or position,
  filter by one or more statuses, company and date range, sort by several fields, paginate.
- **Notes**: a timeline of notes per application.
- **Status history**: every status change is recorded automatically.
- **Companies**: stored per user and de-duplicated by normalized name, so `"Google"`,
  `"google"` and `" Google "` resolve to the same record.
- **Statistics**: total applications, count per status, interview conversion rate,
  offer rate and applications per month.
- **API quality**: consistent error format, request validation, proper HTTP status codes,
  OpenAPI docs, per-user data isolation, health and readiness probes.

## Technology stack

| Concern          | Choice                                         |
|------------------|------------------------------------------------|
| Language         | Python 3.12+ (Docker image uses 3.13)          |
| Web framework    | FastAPI, Uvicorn                               |
| Database         | PostgreSQL 16 (with `pg_trgm` for search)      |
| ORM / driver     | SQLAlchemy 2.x (async), asyncpg                |
| Migrations       | Alembic                                        |
| Validation       | Pydantic v2, pydantic-settings                 |
| Auth             | PyJWT (HS256), pwdlib + Argon2                 |
| Testing          | Pytest, pytest-asyncio, HTTPX                  |
| Tooling          | Ruff (lint + format), GitHub Actions           |
| Packaging        | Docker (multi-stage), Docker Compose           |

## Architecture

```
app/
├── main.py                 # Application factory, middleware, router registration
├── core/
│   ├── config.py           # Typed settings from environment
│   ├── security.py         # Password hashing, JWT encode/decode
│   ├── exceptions.py       # Domain exceptions (NotFound, Conflict, ...)
│   └── error_handlers.py   # Maps every exception to the unified error format
├── db/
│   ├── base.py             # Declarative base, naming conventions, mixins
│   └── session.py          # Async engine and session dependency
├── models/                 # SQLAlchemy ORM models
├── schemas/                # Pydantic request/response models
├── services/               # Business logic, one service per aggregate
└── api/
    ├── deps.py             # Auth and service dependencies
    ├── router.py           # /api/v1 router
    └── routes/             # Thin HTTP handlers
alembic/                    # Migrations
tests/                      # Integration tests against a real PostgreSQL database
```

Requests flow through three layers:

```mermaid
flowchart LR
    Client -->|HTTP + JWT| Routes["API routes<br/>(validation, status codes)"]
    Routes --> Deps["Dependencies<br/>(current user, services)"]
    Deps --> Services["Services<br/>(business rules, ownership)"]
    Services --> ORM["SQLAlchemy models"]
    ORM --> PG[(PostgreSQL)]
```

- **Routes** handle only HTTP concerns: parsing, response models, status codes.
- **Services** own the business rules. Each service is scoped to the authenticated user, so
  every query filters by `user_id`, and another user's resources return `404`, not `403`,
  which keeps their existence hidden.
- **Errors** are raised as domain exceptions and turned into one response shape by
  centralized handlers.

## Database

```mermaid
erDiagram
    users ||--o{ user_sessions : "has"
    users ||--o{ companies : "owns"
    users ||--o{ job_applications : "owns"
    companies ||--o{ job_applications : "receives"
    job_applications ||--o{ application_notes : "has"
    job_applications ||--o{ application_status_history : "records"

    users {
        uuid id PK
        varchar email UK
        varchar hashed_password
        varchar full_name
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    user_sessions {
        uuid id PK
        uuid user_id FK
        varchar refresh_token_hash
        timestamptz expires_at
        timestamptz revoked_at
        timestamptz last_used_at
        timestamptz created_at
    }
    companies {
        uuid id PK
        uuid user_id FK
        varchar name
        varchar normalized_name "unique per user"
        varchar website
        varchar industry
        varchar location
        text description
        timestamptz created_at
        timestamptz updated_at
    }
    job_applications {
        uuid id PK
        uuid user_id FK
        uuid company_id FK
        varchar position
        text job_description
        date application_date
        application_status status
        int salary_min
        int salary_max
        char salary_currency
        varchar job_url
        varchar location
        timestamptz created_at
        timestamptz updated_at
    }
    application_notes {
        uuid id PK
        uuid application_id FK
        text content
        timestamptz created_at
        timestamptz updated_at
    }
    application_status_history {
        uuid id PK
        uuid application_id FK
        application_status from_status
        application_status to_status
        timestamptz changed_at
    }
```

Constraints and indexes:

- `application_status` is a PostgreSQL enum: `wishlist`, `applied`, `interview`, `offer`, `rejected`.
- `UNIQUE (user_id, normalized_name)` on `companies` prevents duplicate companies per user.
- `CHECK` constraints keep salaries non-negative and `salary_min <= salary_max`.
- Deleting a user cascades to all their data. Deleting a company that still has
  applications is blocked (`ON DELETE RESTRICT`, surfaced as `409`).
- Composite indexes `(user_id, status)` and `(user_id, application_date)` back the list
  endpoint. GIN trigram indexes on `companies.name` and `job_applications.position` back
  the `ILIKE` search.

## Quick start (Docker Compose)

Requirements: Docker with Compose v2.

```bash
git clone <repository-url> job-tracker-api
cd job-tracker-api
cp .env.example .env            # optional: every variable has a development default
docker compose up -d --build
```

| URL                                   | Description              |
|---------------------------------------|--------------------------|
| http://localhost:8000/docs            | Swagger UI               |
| http://localhost:8000/redoc           | ReDoc                    |
| http://localhost:8000/openapi.json    | OpenAPI schema           |
| http://localhost:8000/health/ready    | Readiness probe          |

On start-up the API container applies Alembic migrations, then launches Uvicorn. Both the
`db` and `api` services have health checks, and `api` starts only once PostgreSQL is healthy.

To use Swagger UI, call `POST /api/v1/auth/register`, then `POST /api/v1/auth/login`, click
**Authorize** and paste the `access_token`.

Stop the stack with `docker compose down`, or `docker compose down -v` to also remove the
database volume.

## Local development

Requirements: Python 3.12+ and a running PostgreSQL 16 (for example `docker compose up -d db`).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env             # then set JWT_SECRET_KEY
alembic upgrade head
uvicorn app.main:app --reload
```

Useful commands (see `Makefile`):

```bash
make lint                        # ruff check + format check
make format                      # auto-fix and format
make revision m="add column"     # autogenerate a migration
make migrate                     # apply migrations
```

## Environment variables

| Variable                      | Default                                                         | Description |
|-------------------------------|-----------------------------------------------------------------|-------------|
| `ENVIRONMENT`                 | `development`                                                   | `development`, `test` or `production`. Production refuses the default JWT secret. |
| `LOG_LEVEL`                   | `INFO`                                                          | Python logging level. |
| `DATABASE_URL`                | `postgresql+asyncpg://postgres:postgres@localhost:5432/job_tracker` | SQLAlchemy async URL. Compose builds it from the `POSTGRES_*` values. |
| `DB_POOL_SIZE`                | `10`                                                            | Connection pool size. |
| `DB_MAX_OVERFLOW`             | `10`                                                            | Extra connections above the pool size. |
| `DB_ECHO`                     | `false`                                                         | Log SQL statements. |
| `JWT_SECRET_KEY`              | **required**, at least 32 characters                            | Signing key for JWTs. Compose supplies a development-only default. |
| `JWT_ALGORITHM`               | `HS256`                                                         | `HS256`, `HS384` or `HS512`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15`                                                            | Access token lifetime. |
| `REFRESH_TOKEN_EXPIRE_DAYS`   | `7`                                                             | Refresh token lifetime, extended on every refresh. |
| `CORS_ORIGINS`                | `[]`                                                            | JSON list of allowed origins. CORS is disabled when empty. |
| `POSTGRES_USER`               | `postgres`                                                      | Compose: database user. |
| `POSTGRES_PASSWORD`           | `postgres`                                                      | Compose: database password. |
| `POSTGRES_DB`                 | `job_tracker`                                                   | Compose: application database. |
| `POSTGRES_TEST_DB`            | `job_tracker_test`                                              | Compose: test database, created on first start of the `db` volume. |
| `POSTGRES_PORT`               | `5432`                                                          | Compose: host port for PostgreSQL. |
| `API_PORT`                    | `8000`                                                          | Compose: host port for the API. |
| `TEST_DATABASE_URL`           | `postgresql+asyncpg://postgres:postgres@localhost:5432/job_tracker_test` | Database used by the test suite. |
| `RUN_MIGRATIONS`              | `true`                                                          | Set to `false` to skip `alembic upgrade head` in the container entrypoint. |

## Running tests

The suite runs against a **separate PostgreSQL database** (`job_tracker_test`). At session
start it runs `alembic downgrade base` and `alembic upgrade head`, so the migrations
themselves are tested. Tables are truncated after every test.

**In Docker** (no local Python needed):

```bash
docker compose --profile test run --rm --build tests
```

**Locally:**

```bash
docker compose up -d db          # or any PostgreSQL with a job_tracker_test database
pytest
```

> The test database is created by `docker/postgres/init` only when the `db` volume is first
> initialised. If you created the volume before, run
> `docker compose exec db createdb -U postgres job_tracker_test` once.

Coverage by area:

| File                      | Covers |
|---------------------------|--------|
| `test_auth.py`            | Registration, login, validation, expired/forged/wrong-type tokens, refresh rotation, reuse detection, logout, logout-all |
| `test_applications.py`    | CRUD, company resolution, validation, status history, authorization, search, filters, sorting, pagination |
| `test_companies.py`       | CRUD, duplicate detection, delete protection, search, pagination, authorization |
| `test_notes.py`           | Notes CRUD, validation, cross-application and cross-user access |
| `test_stats.py`           | Breakdown, conversion via history, monthly series with empty months, isolation |
| `test_health.py`          | Probes, error format for unknown routes, OpenAPI availability |

## API reference

All endpoints except authentication and health checks require
`Authorization: Bearer <access_token>`. The interactive documentation at `/docs` lists every
schema.

### Authentication: `/api/v1/auth`

| Method | Path          | Description                                    | Success |
|--------|---------------|------------------------------------------------|---------|
| POST   | `/register`   | Create an account                              | 201 |
| POST   | `/login`      | Get an access/refresh token pair               | 200 |
| POST   | `/refresh`    | Exchange a refresh token for a new pair        | 200 |
| POST   | `/logout`     | Revoke the current session                     | 204 |
| POST   | `/logout-all` | Revoke all sessions of the user                | 204 |

### Users: `/api/v1/users`

| Method | Path  | Description              | Success |
|--------|-------|--------------------------|---------|
| GET    | `/me` | Current user             | 200 |
| PATCH  | `/me` | Update `full_name`       | 200 |

### Companies: `/api/v1/companies`

| Method | Path            | Description                                      | Success |
|--------|-----------------|--------------------------------------------------|---------|
| GET    | `/`             | List (`page`, `size`, `q`)                       | 200 |
| POST   | `/`             | Create                                           | 201 |
| GET    | `/{company_id}` | Get one                                          | 200 |
| PATCH  | `/{company_id}` | Partial update                                   | 200 |
| DELETE | `/{company_id}` | Delete (`409` if it still has applications)      | 204 |

### Job applications: `/api/v1/applications`

| Method | Path                                  | Description                   | Success |
|--------|---------------------------------------|-------------------------------|---------|
| GET    | `/`                                   | List with search/filter/sort  | 200 |
| POST   | `/`                                   | Create                        | 201 |
| GET    | `/{application_id}`                   | Get one, including notes      | 200 |
| PATCH  | `/{application_id}`                   | Partial update                | 200 |
| DELETE | `/{application_id}`                   | Delete                        | 204 |
| GET    | `/{application_id}/history`           | Status change history         | 200 |
| GET    | `/{application_id}/notes`             | List notes, newest first      | 200 |
| POST   | `/{application_id}/notes`             | Add a note                    | 201 |
| PATCH  | `/{application_id}/notes/{note_id}`   | Edit a note                   | 200 |
| DELETE | `/{application_id}/notes/{note_id}`   | Delete a note                 | 204 |

Query parameters for `GET /applications`:

| Parameter    | Type                | Description |
|--------------|---------------------|-------------|
| `page`       | int ≥ 1             | Page number, default `1`. |
| `size`       | int 1–100           | Page size, default `20`. |
| `q`          | string              | Case-insensitive search in company name and position. |
| `status`     | enum, repeatable    | `?status=applied&status=interview`. |
| `company_id` | UUID                | Only applications to this company. |
| `date_from`  | date                | Application date, inclusive. |
| `date_to`    | date                | Application date, inclusive. |
| `sort_by`    | enum                | `application_date` (default), `created_at`, `updated_at`, `position`, `company`. |
| `order`      | `asc` / `desc`      | Default `desc`. Applications without a date are always listed last. |

Application rules:

- Provide **exactly one** of `company_id` (an existing company) or `company_name` (reused
  if it exists, created otherwise).
- `status` defaults to `applied`. When the status is anything but `wishlist` and no
  `application_date` is set, it defaults to today (UTC).
- `PATCH` updates only the fields sent. Optional fields can be cleared with `null`.
  `position`, `status` and the company cannot be `null`.

### Statistics: `/api/v1/stats`

| Method | Path                 | Description |
|--------|----------------------|-------------|
| GET    | `/summary`           | Total, per-status counts, conversion metrics |
| GET    | `/status-breakdown`  | Total and count per status (all statuses, zeros included) |
| GET    | `/conversion`        | `interview_conversion_rate` and `offer_rate` |
| GET    | `/monthly?months=12` | Applications per month for the last N months (1–60), empty months included |

Conversion metrics are computed from **status history**, over applications that ever left
the wishlist (`submitted`):

- `interview_conversion_rate = reached_interview / submitted`, where `reached_interview`
  counts applications that were ever in `interview` or `offer`.
- `offer_rate = received_offer / submitted`.

An application that was rejected after an interview still counts towards the interview rate.

### Health

| Method | Path            | Description                                    |
|--------|-----------------|------------------------------------------------|
| GET    | `/health`       | Liveness                                       |
| GET    | `/health/ready` | Readiness, checks the database (`503` if down) |

### Response formats

Collections are paginated:

```json
{ "items": [ ... ], "total": 42, "page": 1, "size": 20, "pages": 3 }
```

Every error has the same shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [
      { "field": "body.salary_currency", "message": "String should match pattern '^[A-Za-z]{3}$'", "type": "string_pattern_mismatch" }
    ]
  }
}
```

| Status | `code`             | When |
|--------|--------------------|------|
| 401    | `unauthorized`     | Missing, invalid, expired or revoked token; wrong credentials |
| 403    | `forbidden`        | Disabled account |
| 404    | `not_found`        | Resource does not exist or belongs to another user |
| 409    | `conflict`         | Duplicate email or company; company still has applications |
| 422    | `validation_error` | Invalid body, query or path parameters |
| 500    | `internal_error`   | Unexpected error (details are logged, not returned) |

## Example requests

```bash
API=http://localhost:8000/api/v1

# Register and log in
curl -s -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"email": "kira@example.com", "password": "Str0ngPassword", "full_name": "Kira"}'

TOKEN=$(curl -s -X POST $API/auth/login -H "Content-Type: application/json" \
  -d '{"email": "kira@example.com", "password": "Str0ngPassword"}' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"

# Create an application; the company is created on the fly
curl -s -X POST $API/applications -H "$AUTH" -H "Content-Type: application/json" -d '{
  "company_name": "Accenture",
  "position": "Junior DevOps Engineer",
  "job_description": "Kubernetes, Terraform, CI/CD pipelines",
  "status": "applied",
  "salary_min": 1500,
  "salary_max": 2200,
  "salary_currency": "EUR",
  "job_url": "https://careers.example.com/jobs/42",
  "location": "Riga, Latvia"
}'
```

Response `201 Created`:

```json
{
  "id": "2c73a4d0-c06e-4ae2-a941-c3965bb84ddf",
  "company": { "id": "8877e9fc-dba9-4f96-9aa0-8096866d00ea", "name": "Accenture" },
  "position": "Junior DevOps Engineer",
  "job_description": "Kubernetes, Terraform, CI/CD pipelines",
  "application_date": "2026-11-25",
  "status": "applied",
  "salary_min": 1500,
  "salary_max": 2200,
  "salary_currency": "EUR",
  "job_url": "https://careers.example.com/jobs/42",
  "location": "Riga, Latvia",
  "notes": [],
  "created_at": "2026-11-25T12:33:02.145200Z",
  "updated_at": "2026-11-25T12:33:02.145200Z"
}
```

```bash
APP_ID=2c73a4d0-c06e-4ae2-a941-c3965bb84ddf

# Move to the interview stage and add a note
curl -s -X PATCH $API/applications/$APP_ID -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"status": "interview"}'
curl -s -X POST $API/applications/$APP_ID/notes -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"content": "Technical interview on Monday at 10:00"}'

# Search, filter and sort
curl -s "$API/applications?q=devops&status=applied&status=interview&sort_by=application_date&order=desc&page=1&size=10" -H "$AUTH"

# Statistics
curl -s $API/stats/summary -H "$AUTH"
curl -s "$API/stats/monthly?months=6" -H "$AUTH"

# Refresh tokens and log out
curl -s -X POST $API/auth/refresh -H "Content-Type: application/json" \
  -d '{"refresh_token": "<refresh_token>"}'
curl -s -X POST $API/auth/logout -H "$AUTH" -o /dev/null -w "%{http_code}\n"   # 204
```

## Design decisions

- **Async stack end-to-end.** FastAPI, SQLAlchemy async sessions and asyncpg keep the
  event loop free. All relationships use explicit loading (`lazy="raise"` by default), so
  hidden N+1 queries fail loudly in development.
- **Server-side sessions behind JWTs.** Each login creates a `user_sessions` row; both
  tokens carry its id (`sid`). Access tokens are checked against that row, so logout takes
  effect immediately instead of waiting for token expiry. Refresh tokens are single-use and
  stored only as a SHA-256 hash. Presenting an already-rotated refresh token revokes the
  whole session, which limits the damage of a stolen token.
- **Uniform timing on login.** Unknown emails still run a dummy Argon2 verification, so
  response time does not reveal which emails are registered.
- **Status history instead of current status only.** The funnel metrics stay correct when
  an application moves on (for example interview → rejected).
- **Race-free company de-duplication.** `INSERT ... ON CONFLICT DO NOTHING` on
  `(user_id, normalized_name)` makes "get or create" safe under concurrent requests.
- **Literal search.** `%` and `_` in search terms are escaped, so user input is never
  treated as a wildcard pattern.
- **Migrations are the source of truth.** The test suite builds its schema through Alembic,
  and `alembic check` reports no drift between models and migrations.
