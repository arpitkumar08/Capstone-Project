# ProcureIQ frontend

Next.js 15 and React 19 portal for contractor, purchasing organization, and administrator workflows. Authentication and procurement data are provided by Django; no in-memory account/session fallback is presented as real authentication.

## Run locally

```powershell
npm install
Copy-Item .env.example .env.local
npm run dev
```

Set `NEXT_PUBLIC_API_BASE_URL` to the Django API (default `https://capstone-project-zpqq.vercel.app/api/v1`; use `http://localhost:8000/api/v1` when running the backend locally). Register a contractor or purchaser organization, or sign in with a Django superuser to access administration. A purchaser must be verified before publishing; a contractor must be verified before submitting.

The optional Next.js `/api/*` bridge forwards requests to Django and requires a DRF token. The old unauthenticated in-memory fallback routes have been removed. The portal normally calls the configured API base URL directly.

## Build

```powershell
npm run build
```

The original compliance workspace remains available in `components/Workspace.tsx` for staff-only bid compliance routes. AI verification is not active; its API endpoint only records a queued request.
