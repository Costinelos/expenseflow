# ExpenseFlow — Internal Expense Management Backend API

![CI](https://github.com/Costinelos/expenseflow/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-blue)
![Django](https://img.shields.io/badge/Django-5.x-092E20)
![DRF](https://img.shields.io/badge/DRF-3.15-red)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED)

**ExpenseFlow** is a modular backend REST API for internal expense tracking and approval workflows, built with **Django 5**, **Django REST Framework**, **SimpleJWT**, **Celery**, **Redis**, and **PostgreSQL**. It implements role-based access control (**RBAC**) with attribute checks (ownership, expense status, and manager approval limits), request correlation logging, database audit history, asynchronous email notifications, and automated CI testing.

---

## Table of Contents

- [Core Features](#core-features)
- [Tech Stack](#tech-stack)
- [Architecture & Workflow](#architecture--workflow)
- [Access Control Matrix (RBAC & Attribute Rules)](#access-control-matrix-rbac--attribute-rules)
- [API Endpoints Reference](#api-endpoints-reference)
- [Quick Start](#quick-start)
  - [1. Docker Compose (Recommended)](#1-docker-compose-recommended)
  - [2. Local Development (Virtualenv)](#2-local-development-virtualenv)
  - [Demo Credentials](#demo-credentials)
- [Project Structure](#project-structure)
- [Engineering & Security Decisions](#engineering--security-decisions)
- [Roadmap](#roadmap)

---

## Core Features

- **JWT Authentication & Session Security:** Custom UUID-based `User` model with short-lived access tokens (`15 min`), rotating refresh tokens (`7 days`), and token blacklisting on logout.
- **Role-Based & Attribute-Aware Permissions:** Distinct roles (`employee`, `manager`, `finance`, `admin`) combined with object-level checks (ownership, draft-only edits, self-approval prevention, and manager `approval_limit` enforcement).
- **Controlled Approval Workflow:** Enforced state transitions (`DRAFT` $\rightarrow$ `SUBMITTED` $\rightarrow$ `APPROVED` / `REJECTED`) with edit/delete locks on finalized expenses and mandatory rejection reasons.
- **Receipt Upload & Validation:** Server-side file extension and size validation for attached expense receipts.
- **Financial Reporting & CSV Export:** Aggregated expenditure analytics by status, category, and month (`GET /api/reports/summary/`), plus downloadable CSV exports (`GET /api/expenses/export-csv/`).
- **Observability & Audit Trail:**
  - *Operational Logs:* `RequestIDMiddleware` injecting `X-Request-ID` headers across HTTP requests and Celery tasks with automatic masking of sensitive keys (`password`, `token`, `secret`, `authorization`).
  - *Audit Trail:* Database change history powered by `django-simple-history` exposed via `GET /api/expenses/{id}/history/`.
- **Asynchronous Processing:** Celery + Redis worker handling post-approval/rejection email notifications dispatched safely via `transaction.on_commit`.
- **Interactive OpenAPI Documentation:** Auto-generated Swagger UI (`/api/docs/`) and ReDoc (`/api/redoc/`) via `drf-spectacular`.

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Language & Framework** | Python 3.12, Django 5.x | Core web framework & ORM |
| **REST API & Docs** | Django REST Framework, `drf-spectacular`, `django-filter` | Serialization, ViewSets, filtering, pagination, OpenAPI 3 / Swagger |
| **Authentication** | `djangorestframework-simplejwt` | Stateless JWT auth with refresh rotation & token blacklisting |
| **Database** | PostgreSQL 16 | Relational persistence, constraints, transactions |
| **Async & Broker** | Celery, Redis 7 | Background email notifications |
| **Audit & Logging** | `django-simple-history`, custom JSON/RequestID middleware | Database history tracking & structured request tracing |
| **Containers & CI** | Docker (multi-stage), Docker Compose, GitHub Actions | Reproducible environments, health checks, automated test pipeline |

---

## Architecture & Workflow

### System Architecture

```mermaid
flowchart LR
    Client[Client / Swagger UI] -->|HTTP + X-Request-ID| Web[Django REST API / Gunicorn]
    Web --> Auth[SimpleJWT + Permissions]
    Web --> DB[(PostgreSQL 16)]
    Web -->|transaction.on_commit| Redis[(Redis 7 Broker)]
    Redis --> Worker[Celery Worker]
    Worker --> DB
    Worker --> Mail[Email Backend]
```

### Expense State Machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Create Expense
    DRAFT --> SUBMITTED: POST /submit/ (Owner)
    SUBMITTED --> APPROVED: POST /approve/ (Manager within limit / Admin)
    SUBMITTED --> REJECTED: POST /reject/ (Manager / Admin + reason)
    APPROVED --> [*]
    REJECTED --> [*]
```

---

## Access Control Matrix (RBAC & Attribute Rules)

| Capability / Endpoint | `employee` | `manager` | `finance` | `admin` |
| :--- | :---: | :---: | :---: | :---: |
| Create, edit, or delete own `DRAFT` expense | Yes | Yes | Yes | Yes |
| Submit own `DRAFT` expense (`POST /submit/`) | Yes | Yes | Yes | Yes |
| List & view expenses (`GET /expenses/`) | Own only | All | All | All |
| Approve expense (`POST /approve/`) | No | If `amount <= approval_limit` | No | Unlimited |
| Reject expense (`POST /reject/`) | No | Yes (reason required) | No | Yes (reason required) |
| View expense audit history (`GET /expenses/{id}/history/`) | Own only | All | All | All |
| Export expenses CSV (`GET /expenses/export-csv/`) | Own only | All | All | All |
| Manage categories (`POST/PATCH/DELETE /categories/`) | No | Yes | No | Yes |
| View financial summary (`GET /reports/summary/`) | No | Yes | Yes | Yes |

---

## API Endpoints Reference

### Authentication & Profile
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/login/` | Public | Obtain JWT `access` and `refresh` tokens |
| `POST` | `/api/auth/refresh/` | Public | Rotate refresh token and issue new access token |
| `POST` | `/api/auth/logout/` | Authenticated | Blacklist active refresh token |
| `GET` | `/api/auth/me/` | Authenticated | Retrieve current user profile, role, and `approval_limit` |

### Expenses & Workflow
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/expenses/` | Authenticated | Paginated list with `?status=`, `?category=`, `?search=`, `?ordering=` |
| `POST` | `/api/expenses/` | Authenticated | Create new expense in `DRAFT` status (supports receipt upload) |
| `GET` | `/api/expenses/{id}/` | Authenticated + Visibility | Retrieve expense details (`404` if unauthorized) |
| `PATCH` | `/api/expenses/{id}/` | Owner (`DRAFT` only) | Update draft expense fields |
| `DELETE` | `/api/expenses/{id}/` | Owner (`DRAFT` only) | Delete draft expense |
| `POST` | `/api/expenses/{id}/submit/` | Owner | Transition `DRAFT` $\rightarrow$ `SUBMITTED` |
| `POST` | `/api/expenses/{id}/approve/` | Manager / Admin | Transition `SUBMITTED` $\rightarrow$ `APPROVED` (enforces `approval_limit`) |
| `POST` | `/api/expenses/{id}/reject/` | Manager / Admin | Transition `SUBMITTED` $\rightarrow$ `REJECTED` (requires `rejection_reason`) |
| `GET` | `/api/expenses/{id}/history/` | Authenticated + Visibility | Full audit trail of field and status changes |
| `GET` | `/api/expenses/export-csv/` | Authenticated | Export filtered visible expenses as CSV |

### Categories, Reports & System
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/categories/` | Authenticated | List active expense categories and monthly budgets |
| `POST/PATCH/DELETE` | `/api/categories/{id}/` | Manager / Admin | Create, update, or deactivate expense categories |
| `GET` | `/api/reports/summary/` | Manager / Finance / Admin | Aggregated totals by status, category, and month |
| `GET` | `/api/docs/` | Public | Interactive Swagger UI |
| `GET` | `/api/schema/` | Public | Raw OpenAPI 3.0 schema |
| `GET` | `/health/` | Public | Service health check (database & application status) |

---

## Quick Start

### 1. Docker Compose (Recommended)

```bash
git clone [https://github.com/Costinelos/expenseflow.git](https://github.com/Costinelos/expenseflow.git)
cd expenseflow
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
```

Once running, open:
- **Swagger UI:** `http://localhost:8000/api/docs/`
- **ReDoc:** `http://localhost:8000/api/redoc/`
- **Django Admin:** `http://localhost:8000/admin/`
- **Health Check:** `http://localhost:8000/health/`

### 2. Local Development (Virtualenv)

```bash
git clone [https://github.com/Costinelos/expenseflow.git](https://github.com/Costinelos/expenseflow.git)
cd expenseflow
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements/dev.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Run the automated test suite:

```bash
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test -v 2
```

### Demo Credentials

Running `python manage.py seed_demo` populates sample categories, expenses across statuses, and one test user per role:

| Role | Email | Password | Approval Limit |
| :--- | :--- | :--- | :--- |
| **Employee** | `employee@demo.ro` | `Demo1234!` | `0.00 RON` |
| **Manager** | `manager@demo.ro` | `Demo1234!` | `2500.00 RON` |
| **Finance** | `finance@demo.ro` | `Demo1234!` | `0.00 RON` |
| **Admin** | `admin@demo.ro` | `Demo1234!` | `10000.00 RON` |

---

## Project Structure

```text
expenseflow/
├── apps/
│   ├── common/                  # RequestIDMiddleware, sensitive log filter, health check, seed_demo
│   │   └── management/commands/ # seed_demo.py
│   ├── users/                   # Custom UUID User model, RBAC roles, JWT auth & /me endpoints
│   ├── expenses/                # Expense & Category models, ViewSets, filters, workflow, Celery tasks
│   └── reports/                 # Financial summary ORM selectors, RBAC-protected report views & tests
├── config/
│   ├── settings/                # Environment-split settings (base.py, dev.py, test.py, prod.py)
│   ├── celery.py                # Celery application configuration
│   └── urls.py                  # Root URL routing & OpenAPI schema endpoints
├── docker/
│   └── Dockerfile               # Multi-stage Dockerfile (non-root user)
├── .github/workflows/
│   └── ci.yml                   # Automated GitHub Actions test & check pipeline
├── requirements/                # Split dependencies (base.txt, dev.txt, prod.txt)
├── docker-compose.yml           # PostgreSQL, Redis, Django web, and Celery worker stack
└── manage.py
```

---

## Engineering & Security Decisions

1. **Separated Read Selectors:** Complex database aggregations (`apps/reports/selectors.py`) are decoupled from HTTP views so reporting queries stay reusable and easy to test.
2. **IDOR Prevention (`404` over `403`):** `ExpenseViewSet.get_queryset()` scopes records by user visibility at the ORM level before object lookup. Unauthorized requests for another employee's expense receive `404 Not Found` instead of `403 Forbidden`, preventing resource enumeration.
3. **Transactional Outbox Safety (`transaction.on_commit`):** Celery tasks (`notify_expense_decision`) are enqueued strictly inside `transaction.on_commit` callbacks with the HTTP `X-Request-ID` propagated, guaranteeing workers never execute against uncommitted transactions and logs remain traceable end-to-end.
4. **Operational Logging vs. Audit Trail:** Ephemeral structured logs (with sensitive field redaction) are kept separate from persistent database history (`django-simple-history`), ensuring traceability of who approved, rejected, or modified any expense.
5. **Container & Secret Hygiene:** Multi-stage Docker builds run under a non-root `app` user, environment variables are externalized (`.env` excluded from Git), and settings are split cleanly across `dev`, `test`, and `prod`.

---

## Roadmap

- [ ] Extract business workflow transitions into a dedicated `services.py` layer with `select_for_update()` locking
- [ ] Add `PAID` settlement transition (`POST /api/expenses/{id}/pay/`) for the `finance` role
- [ ] Configure DRF endpoint throttling for login brute-force protection
- [ ] Expand unit & integration test coverage across edge cases
