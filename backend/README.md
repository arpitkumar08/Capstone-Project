# ProcureIQ Django API

The backend provides PostgreSQL persistence, Django password authentication, DRF token authentication, organization memberships, procurement workflow APIs, configurable storage, and audit events.

## Setup

Install PostgreSQL and create a local application role/database. Copy `.env.example` to `.env`; replace the local database password and generate a private Django secret key. Then:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8000
```

The API is served at `http://localhost:8000/api/v1`. Use `frontend/.env.example` as the frontend API URL reference. No production administrator credentials or sample organizations are created by migrations.

For the current Vercel deployment, set `DJANGO_ALLOWED_HOSTS` to include `capstone-project-zpqq.vercel.app` and `CORS_ALLOWED_ORIGINS` to include `https://capstone-project-mu-henna.vercel.app` in the backend deployment environment, then redeploy the backend. Keep any other hosts or origins the deployment needs in those comma-separated values.

## Authentication and roles

Self-registration at `POST /api/v1/auth/register` creates a Django user, an organization, an owner membership, and a DRF token. Passwords are hashed with Django's configured password hashers. Send `Authorization: Token <key>` with authenticated API calls. `POST auth/logout` revokes the user's token. Administrator endpoints require `is_staff`; create those users locally with `python manage.py createsuperuser`.

Every organization operation checks an active membership. Purchasers can manage their own opportunities; contractors can manage their own submissions. Submission records remain sealed until the opportunity deadline or close. File downloads check organization membership and workflow state. Existing bid compliance routes are staff-only.

## Storage

`FileField` content is retained through Django's storage API. Development uses `FileSystemStorage` in `PROCUREMENT_MEDIA_ROOT` (default `backend/media`). Production can set `PROCUREMENT_STORAGE_BACKEND` to a Django storage backend class supplied by the deployment environment. Procurement uploads have a configurable 1–25 MB limit (`admin/settings`, 25 MB default), an extension allowlist, and basic signature checks. Files are never exposed through an unauthenticated media URL.

## Workflow

Opportunity transitions: Draft → Published → Closed → Awarded, with Cancelled allowed from Draft, Published, or Closed. Publishing requires a future deadline and verified purchaser organization. Submission transitions are enforced by `POST /submissions/{id}` actions: submit, review, clarify, resubmit, withdraw, evaluate, accept, and reject. Submissions require a verified contractor, proposal, at least one document, and a deadline that has not passed. Purchaser evaluation and review are blocked until bid opening. Award publication requires a closed opportunity, an accepted submission, and a written rationale.

Clarification messages and evaluations are stored with authors and timestamps. Audit events capture account, organization, opportunity, submission, award, membership, moderation, and settings actions. Audit APIs are read-only to administrators.

## Checks and migrations

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate
```

The current environment must have the configured PostgreSQL service running for `migrate`. Workflow tests can run with a temporary in-memory SQLite database when a local PostgreSQL role cannot create test databases:

```powershell
$env:DJANGO_DB_ENGINE = "django.db.backends.sqlite3"
$env:DJANGO_DB_NAME = ":memory:"
python manage.py test procurement
```

AI verification is only recorded as a queued job; no processing worker exists.
