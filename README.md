# ExpenseFlow — Enterprise Expense Management Backend API

![CI](https://github.com/Costinelos/expenseflow/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-blue)
![Django](https://img.shields.io/badge/Django-5.x-092E20)
![DRF](https://img.shields.io/badge/DRF-3.15-red)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED)

**ExpenseFlow** is a production-ready internal expense reimbursement and approval REST API built with **Django 5**, **Django REST Framework**, **SimpleJWT**, **Celery**, **Redis**, and **PostgreSQL**. It implements a multi-step approval state machine backed by **RBAC** (Role-Based Access Control) and **ABAC** (Attribute-Based Access Control), structured JSON logging with request correlation IDs, persistent database audit trails, asynchronous notifications, and automated CI/CD.

---

## Table of Contents

- [Core Features](#core-features)
- [Tech Stack](#tech-stack)
- [Architecture & Workflow](#architecture--workflow)
- [Access Control Matrix (RBAC & ABAC)](#access-control-matrix-rbac--abac)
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

- **JWT Authentication & Session Hardening:** Custom UUID-based `User` model with short-lived access tokens (`15 min`), rotating refresh tokens (`7 days`), token blacklisting on logout, and endpoint throttling.
- **Hybrid RBAC + ABAC Authorization:** Role permissions (`employee`, `manager`, `finance`, `admin`) combined with attribute rules (ownership, expense status, self-approval prevention, and manager `approval_limit` thresholds).
- **Controlled Approval Workflow:** Enforced state transitions (`DRAFT` $\rightarrow$ `SUBMITTED` $\rightarrow$ `APPROVED` / `REJECTED`) with edit/delete locks on finalized expenses and mandatory rejection reasons.
- **Receipt Upload & Validation:** Strict server-side file extension and size validation for attached expense receipts.
- **Financial Reporting & CSV Export:** Aggregated expenditure analytics by currency, status, category, and month (`GET /api/reports/summary/`), plus downloadable CSV exports (`GET /api/expenses/export-csv/`).
- **Dual Observability & Audit Trail:**
  - *Operational Logs:* `RequestIDMiddleware` injecting `X-Request-ID` headers across HTTP requests and Celery tasks with automatic masking of sensitive keys (`password`, `token`, `secret`, `authorization`).
  - *Audit Trail:* Immutable database change history powered by `django-simple-history` exposed via `GET /api/expenses/{id}/history/`.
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
| **Async & Broker** | Celery, Redis 7 | Background email notifications & task retries |
| **Audit & Logging** | `django-simple-history`, custom JSON/RequestID middleware | Database history tracking & structured request tracing |
| **Containers & CI** | Docker (multi-stage), Docker Compose, GitHub Actions | Reproducible environments, health checks, automated test pipeline |

---

## Architecture & Workflow

### System Architecture

```mermaid
flowchart LR
    Client[Client / Swagger UI] -->|HTTP + X-Request-ID| Web[Django REST API / Gunicorn]
    Web --> Auth[SimpleJWT + RBAC/ABAC]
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

## Access Control Matrix (RBAC & ABAC)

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
│   └── Dockerfile               # Multi-stage production Dockerfile (non-root user)
├── .github/workflows/
│   └── ci.yml                   # Automated GitHub Actions test & check pipeline
├── requirements/                # Split dependencies (base.txt, dev.txt, prod.txt)
├── docker-compose.yml           # PostgreSQL, Redis, Django web, and Celery worker stack
└── manage.py
```

---

## Engineering & Security Decisions

1. **Separated Read Selectors & Thin Views:** Complex database aggregations (`apps/reports/selectors.py`) are decoupled from HTTP request/response handling so queries stay reusable, testable, and free of N+1 bottlenecks.
2. **IDOR Prevention (`404` over `403`):** `ExpenseViewSet.get_queryset()` scopes records by user visibility at the ORM level before object lookup. Unauthorized requests for another employee's expense receive `404 Not Found` instead of `403 Forbidden`, preventing resource enumeration.
3. **Transactional Outbox Safety (`transaction.on_commit`):** Celery tasks (`notify_expense_decision`) are enqueued strictly inside `transaction.on_commit` callbacks with the HTTP `X-Request-ID` propagated, guaranteeing workers never execute against uncommitted transactions and logs remain traceable end-to-end.
4. **Operational Logging vs. Compliance Audit Trail:** Ephemeral structured logs (with sensitive field redaction) are kept separate from persistent database history (`django-simple-history`), ensuring full traceability of who approved, rejected, or modified any expense.
5. **Container & Secret Hygiene:** Multi-stage Docker builds run under a non-root `app` user, environment variables are strictly externalized (`.env` excluded from Git), and settings are split cleanly across `dev`, `test`, and `prod`.

---

## Roadmap

- [ ] Add `PAID` settlement transition (`POST /api/expenses/{id}/pay/`) for the `finance` role
- [ ] Department-level budget caps and multi-tier approval chains
- [ ] Signed HMAC-SHA256 outbound webhooks for ERP/accounting integration
- [ ] Cloud object storage (`django-storages` + S3/MinIO) for production receipt attachments
