# ProcureIQ — Project Overview

> This document summarizes the project as it exists in the repository and in the current chat. Features described as future ideas are suggestions, not commitments.

## What the project does

ProcureIQ is a role-based procurement platform that connects purchasing organizations with contractors. Purchasing organizations can publish opportunities, receive sealed submissions, review proposals, request clarifications, evaluate bidders, and publish award decisions. Contractors can discover opportunities, upload proposal documents, submit bids, and track their status. Platform administrators moderate organizations and users, manage settings, and review audit history.

The repository also contains an earlier bid-compliance workspace and related APIs. Those legacy compliance APIs are restricted to Django staff users; the main procurement portal uses the newer organization and opportunity workflows.

## Users and capabilities

- **Contractors:** maintain their organization profile, browse published opportunities, prepare and submit proposals with documents, follow submission status, respond to clarification requests, and download authorized documents.
- **Purchasing organizations:** create and publish opportunities, manage deadlines and requirements, inspect submissions after bids open, evaluate proposals, request clarifications, accept or reject submissions, and publish an award with a rationale.
- **Platform administrators:** verify or suspend organizations, manage accounts and memberships, configure registration and upload limits, and inspect audit history.

## Current workflow and safeguards

1. A user registers as a contractor or purchaser and becomes an owner of that organization. Administrator accounts are provisioned separately.
2. An administrator verifies an organization before it can publish opportunities or submit bids.
3. A purchaser creates an opportunity draft and publishes it with a future deadline.
4. Contractors submit proposals and supporting documents. Submissions are sealed until the opportunity is closed or the deadline passes.
5. Purchasers review, clarify, evaluate, accept or reject submissions, then publish an award decision with a written rationale.

The backend enforces organization membership, role permissions, deadlines, and allowed state transitions. It records workflow and administrative events in an audit log. Document downloads are authorized through the API; uploads have configurable size limits, an extension allowlist, and basic file-signature checks.

## Technology stack

| Area | Current technology |
| --- | --- |
| Frontend | Next.js 15, React 19, TypeScript 5.7, CSS, lucide-react |
| Backend/API | Python, Django 5.2, Django REST Framework, django-cors-headers |
| Database | PostgreSQL via psycopg; Django can be configured for SQLite in local checks |
| Authentication | Django password hashing and validation; DRF token authentication |
| File storage | Django storage API; local filesystem by default, configurable backend for deployment |
| Frontend/backend connection | JSON REST API at `/api/v1`; optional Next.js API bridge |
| Configuration | Environment variables loaded with python-dotenv; example env files are provided |

The frontend package also exposes development, production build/start, and lint scripts. Backend dependencies are listed in `backend/requirements.txt`.

## AI: current state

**There is no working AI analysis or AI worker in the current implementation.** The existing AI verification endpoint only records a request with queued status. It does not analyze tender documents, verify compliance, score proposals, or produce recommendations. Current organization verification is an administrator review flag, not an external registry or AI check.

## Possible future AI features

These are potential features that fit the project; the repository does not establish them as approved or scheduled work:

- **Tender document extraction:** extract deadlines, eligibility rules, required forms, and evaluation criteria from uploaded tender files.
- **Bid completeness checks:** compare a contractor’s submission against stated requirements and flag missing documents or unanswered criteria before submission.
- **Requirement-to-evidence mapping:** show reviewers which proposal passages or attachments appear to address each tender requirement, with source references.
- **Reviewer assistance:** summarize long proposals and organize evidence against the purchaser’s published criteria. Keep final scoring and award decisions with human reviewers.
- **Document classification and search:** identify document types and enable semantic search over opportunities and authorized documents.
- **Risk and anomaly flags:** surface possible inconsistencies, duplicate content, unusual pricing, or missing information for human investigation, without making automatic accusations or disqualifications.
- **Workflow assistant:** answer questions about a tender using only its authorized documents and cite the source passages.

### Suggested order for exploring AI work

1. Define a narrow use case and success criteria, such as missing-document detection.
2. Create a background job and status lifecycle for queued, processing, completed, and failed analysis; store model/version and timestamps.
3. Build document extraction with page or passage references so every result can be checked against its source.
4. Add human review, correction, and feedback before considering any decision-support scores.
5. Evaluate quality on representative, permission-safe sample tenders; measure false positives and missed requirements.
6. Add privacy, retention, access-control, audit, and provider-cost policies before processing real procurement documents with an external model.

No AI provider, model, vector database, or background worker is currently specified by the project. Those choices should follow the selected use case and deployment constraints.

## Known gaps and limitations

- No AI analysis worker or active AI feature is connected.
- No external email, notification, payment, or registry-verification service is connected.
- Organization verification requires administrator review.
- Upload validation is not malware scanning.
- Production object-storage lifecycle, audit retention, and database-level immutability need deployment decisions.
- Registration currently creates one organization per account; administrators can attach additional memberships.

## Setup references

Use the root `README.md`, `backend/README.md`, and `frontend/README.md` for local setup, environment variables, API behavior, and workflow details. In brief, the backend requires PostgreSQL configuration and Django migrations; the frontend runs with Node/npm and points to the Django API using `NEXT_PUBLIC_API_BASE_URL`.

## Source of truth and scope

This overview was prepared from the repository documentation and implementation present in the workspace, plus the request in this chat. The chat itself contains no additional product requirements or confirmed future-feature list. Update this document as decisions are made so proposed ideas do not get mistaken for implemented behavior.
