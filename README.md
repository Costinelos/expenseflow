# ExpenseFlow — Internal Expense Management Backend API

![CI](https://github.com/Costinelos/expenseflow/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-blue)
![Django](https://img.shields.io/badge/Django-5.x-092E20)
![DRF](https://img.shields.io/badge/DRF-3.15-red)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED)

**ExpenseFlow** is a modular backend REST API for internal expense tracking and multi-step reimbursement workflows, built with **Django 5**, **Django REST Framework**, **SimpleJWT**, **Celery**, **Redis**, and **PostgreSQL**. It separates business logic into a transactional **Service Layer**, **Selectors**, and pure **ABAC Policy** functions, backed by request correlation logging, database audit history, asynchronous notifications, and automated CI testing.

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

- **Layered Domain Architecture:** Clean separation between thin DRF views (`views.py`), read queries (`selectors.py`), pure attribute-based authorization rules (`policies.py`), domain exceptions (`exceptions.py`), and atomic write workflows (`services.py`).
- **JWT Authentication & Rate Limiting:** Custom UUID-based `User` model with short-lived access tokens (`30 min`), rotating refresh tokens (`7 days`), token blacklisting on logout, and DRF request throttling.
- **Hybrid RBAC + ABAC Authorization:** Role permissions (`employee`, `manager`, `finance`, `admin`) combined with attribute rules evaluated in `policies.py` (ownership, expense status, self-approval prevention, manager `approval_limit`, and category `monthly_budget` enforcement).
- **End-to-End Reimbursement State Machine:** Enforced state transitions (`DRAFT` -> `SUBMITTED` -> `APPROVED` -> `REIMBURSED`, or `REJECTED`) protected by `transaction.atomic()` and row-level `select_for_update()` locking.
- **Receipt Upload & Validation:** Server-side file extension (`pdf`, `jpg`, `jpeg`, `png`) and size (`5 MB`) validation for attached expense receipts.
- **Financial Reporting & CSV Export:** Aggregated expenditure analytics by status, category, and month (`GET /api/reports/summary/`), plus downloadable CSV exports (`GET /api/expenses/export-csv/`).
- **Observability & Audit Trail:**
  - *Operational Logs:* `RequestIDMiddleware` injecting `X-Request-ID` headers across HTTP requests and Celery tasks with automatic masking of sensitive keys (`password`, `token`, `secret`, `authorization`).
  - *Audit Trail:* Immutable database change history powered by `django-simple-history` exposed via `GET /api/expenses/{id}/history/`.
- **Asynchronous Processing:** Celery + Redis worker handling post-approval/rejection email notifications dispatched safely via `transaction.on_commit`.
- **Interactive OpenAPI Documentation:** Auto-generated Swagger UI (`/api/docs/`) and ReDoc (`/api/redoc/`) via `drf-spectacular`.

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Language & Framework** | Python 3.12, Django 5.x | Core web framework & ORM |
| **REST API & Docs** | Django REST Framework, `drf-spectacular`, `django-filter` | Serialization, ViewSets, throttling, filtering, pagination, OpenAPI 3 / Swagger |
| **Authentication** | `djangorestframework-simplejwt` | Stateless JWT auth with refresh rotation & token blacklisting |
| **Database** | PostgreSQL 16 | Relational persistence, constraints, row-level locking (`select_for_update`) |
| **Async & Broker** | Celery, Redis
