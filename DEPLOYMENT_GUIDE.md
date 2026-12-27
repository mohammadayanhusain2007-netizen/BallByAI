# BallByAI Deployment Guide

This guide describes the verified project settings and the remaining production setup. It does not imply that a hosting account, service, domain, or production database has already been created.

## Frontend: Vercel

Import the existing GitHub repository; do not create a duplicate repository. Configure the project as follows:

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Framework preset | Vite |
| Node.js version | 24 |
| Install command | `npm ci` |
| Build command | `npm run build` |
| Output directory | `dist` |

Set `VITE_API_BASE_URL` to the public HTTPS origin of the backend before the production build. It must not contain a trailing slash. This is a public URL, not a credential. Do not place Gemini or CricketData keys in Vercel. The Vercel rewrite in `frontend/vercel.json` serves the React Router app for direct navigation to client-side routes.

The frontend uses credentialed HTTP requests and WebSockets. The backend's `CORS_ORIGINS` must include the exact deployed frontend origin. For reliable cookie login across browsers, prefer HTTPS custom domains under the same registrable domain (for example, `app.example.com` and `api.example.com`); browser third-party-cookie restrictions can interfere when using unrelated `vercel.app` and backend-host domains.

## Backend: Render or another persistent ASGI host

Use an always-on service that supports FastAPI, long-lived WebSocket connections, PostgreSQL, and Redis. Do not use a serverless-only runtime for this backend. With the provided Dockerfile, configure the repository root as the Docker build context and `backend/Dockerfile` as the Dockerfile. The image applies Alembic migrations before starting Uvicorn and listens on the host-provided `PORT`.

The equivalent command for a native Python service, with its working directory set to `backend`, is:

```sh
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers
```

Set the health-check path to `/api/health`. Keep one backend worker until Redis Pub/Sub and provider synchronization are verified on the chosen host.

Configure these values in the backend host's secret/configuration settings:

| Variable | Requirement |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | Managed PostgreSQL connection URL. The SQLAlchemy async driver must be `asyncpg` (`postgresql+asyncpg://...`). |
| `REDIS_URL` | Reachable managed Redis URL; required for production WebSocket Pub/Sub and health status. |
| `JWT_SECRET` | Random secret of at least 32 characters; never reuse a checked-in or development value. |
| `APP_PUBLIC_URL` | Public HTTPS frontend URL. |
| `CORS_ORIGINS` | Comma-separated exact HTTPS browser origins, with no trailing slash. |
| `CONTENT_SECURITY_POLICY` | Production CSP. Its `connect-src` must allow only the frontend and required HTTPS/WSS API origins. |
| `AI_PROVIDER` | `gemini` |
| `AI_ENABLED` | `true` only after a valid backend-only Gemini key is configured. |
| `GEMINI_API_KEY` | Secret; backend only. |
| `AI_MODEL` | `gemini-3.5-flash-lite` unless a currently supported model has been verified. |
| `CRICKET_API_KEY` | Secret; backend only. Keep unset until the account quota and required match-data entitlements are confirmed. |
| `CRICKET_DATA_BASE_URL` | `https://api.cricapi.com/v1` |
| `CRICKET_DATA_CACHE_SECONDS` | Choose a value consistent with the CricketData plan/quota; do not increase polling to work around a quota response. |
| `ADMIN_BOOTSTRAP_TOKEN` | Optional, short-lived secret used only for the documented one-time admin bootstrap; remove it immediately after use. |

Never paste keys, database URLs, or passwords into source control, frontend variables, issues, or chat. Rotate any credentials previously exposed outside a secret manager.

## Database and existing data

Production configuration rejects SQLite. The repository has Alembic schema migrations; the container applies them at startup. Schema migration is not the same as copying application rows from SQLite to PostgreSQL.

The local `ballbyai.db` is excluded from Git because it contains user and application records. Before moving any records:

1. Make a separate SQLite backup using SQLite's online backup API; do not edit or move the only copy.
2. Provision a private PostgreSQL database and confirm that it is empty or has a verified backup.
3. Apply and verify migrations against a disposable PostgreSQL database first.
4. Use a reviewed, tested data-transfer procedure that preserves foreign keys and integer IDs/sequences; compare per-table counts and representative non-sensitive invariants.
5. Keep the SQLite original and backup unchanged until production login, match, prediction, chat, and restart-persistence checks pass.

No SQLite-to-PostgreSQL row-transfer utility is included in this repository. Do not point the running application at a new database and assume that existing rows were migrated.

## API integrations and WebSockets

- Gemini and CricketData credentials belong only in the backend host's secret settings.
- `GET /api/health` is the HTTP readiness check; production health also depends on Redis WebSocket Pub/Sub.
- `/ws` serves the local demo match stream; `/ws/cricket` subscribes to CricketData match updates. Use `wss://` in production.
- The CricketData account previously returned a daily quota-limit response. Confirm its current quota and access to scorecards/ball-by-ball before enabling ongoing polling.
- When a provider is unconfigured, unavailable, or rate-limited, the application should show the backend's explicit error/stale-state response. Demo simulator output remains labelled as synthetic and must not be presented as real coverage.

## Local release checks

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm.cmd ci
npm.cmd run build
npm.cmd test
npm.cmd run lint
Pop-Location
```

After deployment, verify the live HTTPS health endpoint, browser network/API requests, registration/login/logout, provider error handling, direct navigation to nested routes, WebSocket upgrade/reconnect, and responsive layouts. Record provider responses and data provenance; a successful health check alone does not establish integration or competition readiness.
