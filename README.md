# ProcureIQ

ProcureIQ is a role-based procurement application with a Next.js 15 frontend and Django REST API backed by PostgreSQL. It supports contractor and purchasing organization portals, administrator moderation, secure submissions, document storage, evaluations, awards, and audit history. Existing bid compliance models and screens remain in the repository; legacy compliance APIs are now limited to Django staff users.

## Local setup

1. Install PostgreSQL and create a local database/user. Do not reuse a production password.
2. Copy `backend/.env.example` to `backend/.env`, then set a private `DJANGO_SECRET_KEY` and local database password.
3. In PowerShell:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8000
```

4. In another PowerShell terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Register a contractor or purchasing organization. The first purchaser/contractor is unverified; sign in as the Django superuser to the admin portal and verify the organization before it publishes opportunities or submits bids. Public self-service registration creates only organization owners; platform administrator accounts are created with `createsuperuser`.

## Architecture and security decisions

- Django owns passwords, identity, organization memberships, role checks, state transitions, deadlines, and audit events. API clients use DRF token authentication with `Authorization: Token …`; logout revokes that user token. Keep the frontend and API on HTTPS in production and protect browser sessions from script injection.
- Each self-registration creates one organization owner membership. Administrators can add memberships and change roles. Every non-admin action is scoped to an active organization membership. Platform administration requires a Django staff account.
- Published opportunities are visible to authenticated accounts. Drafts are private to the purchaser organization. Submissions are sealed until the opportunity deadline or closure; only the contractor can see its own private submission. Purchasers can inspect submissions after bid opening. Server-side transitions and deadlines are authoritative.
- Organization verification is required before publishing or submitting. Admin suspension/reactivation requires a reason. Privileged actions and workflow changes are recorded in the audit log.
- Files are stored with Django's configured storage backend (local filesystem by default, under `backend/media/`). The storage backend can be replaced with a configured Django storage backend using `PROCUREMENT_STORAGE_BACKEND`. Uploads are limited to 25 MB by default and checked for extension and basic file signature. Downloads pass through authorization endpoints; media files are not served as public static assets.
- Passwords use Django's password hashers and validators. Token auth uses an explicit authorization header rather than cookies, so cross-site request forgery is not the authentication mechanism. CORS origins are configurable.
- The existing AI verification endpoint only records a queued request. No AI analysis worker is implemented or claimed.

## API overview

API base: `http://localhost:8000/api/v1`

- `POST auth/register`, `POST auth/login`, `POST auth/logout`, `GET auth/me`
- `GET/POST opportunities`, `GET/PATCH opportunities/{id}`, `POST opportunities/{id}/award`
- `GET/POST submissions`, `GET/PATCH/POST submissions/{id}` (POST accepts workflow `action` values)
- `POST uploads` with multipart `file` plus `opportunity` or `submission`; `GET documents/{id}/download`
- `GET/PATCH organizations/{id}` for an active member and organization owner profile edits
- Administrator: `GET/PATCH admin/organizations`, `GET/POST/PATCH admin/users`, `GET admin/audit`, `GET/PATCH admin/settings`
- Existing `/bids`, `/jobs`, `/reviews`, and `/audit-logs` compliance routes require a staff account.

List endpoints return `{data, total, page, limit}` where pagination applies. Errors use a JSON `error` or field-keyed validation response. Opportunity states are Draft, Published, Closed, Awarded, and Cancelled. Submission states are Draft, Submitted, Under Review, Clarification Requested, Resubmitted, Accepted, Rejected, and Withdrawn. Invalid transitions return HTTP 409.

## Environment configuration

See `backend/.env.example` and `frontend/.env.example`. `DJANGO_SECRET_KEY` must be replaced before deployment; DEBUG must be disabled and `DJANGO_ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS` restricted to the deployment. Set `PROCUREMENT_MEDIA_ROOT` and `PROCUREMENT_STORAGE_BACKEND` for the desired storage service. Do not commit `.env` files, uploaded documents, or production credentials.

## Current limitations

Registration creates one organization per account; administrators can attach additional memberships. Organization verification is an administrator review flag, not an external registry check. File validation checks extension and basic signatures but does not scan for malware. Audit history is append-only through application APIs, but database-level immutability/retention controls and production object-storage lifecycle policy remain deployment concerns. No external email, notifications, AI worker, or payment service is connected.
