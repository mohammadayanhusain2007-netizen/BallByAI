# BallByAI

Cricket Meets Intelligence. A real-time FastAPI and React cricket match centre.

## Run locally

```powershell
python -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r backend/requirements.txt
.\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1
```

- Website: http://127.0.0.1:5173
- API docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/health

For deployments where the API is hosted separately, set `VITE_API_BASE_URL` in the frontend environment (see `frontend/.env.example`) and configure matching backend `CORS_ORIGINS`.
For an existing database, back it up and apply pending additive migrations with Alembic before starting the updated backend. Do not point this command at a production database without a verified backup and explicit approval.

## Deployment

Deployment configuration and production prerequisites are documented in [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md). The current workspace has not yet been deployed: the GitHub repository initially contained only this README, and no Vercel/backend hosting project or production database/Redis connection has been verified.

The local SQLite database contains application records and is intentionally excluded from Git. Never publish it or `.env` files. Production requires PostgreSQL, Redis, HTTPS, and backend-only provider credentials. The app keeps the synthetic simulator visibly labelled as demo data; provider quota or missing data is reported rather than replaced with fabricated live scores.

## Stack

React/TypeScript, Vite, Tailwind CSS, Framer Motion, TanStack Query, FastAPI, SQLAlchemy, SQLite local development/PostgreSQL production, Redis-backed production rate limits and WebSocket Pub/Sub. A mocked cross-worker Pub/Sub test passes, but verify against the deployed Redis service before scaling API workers.

## Verification and release status

The current deployment state and checks are recorded in [BALLBYAI_PRODUCTION_DEPLOYMENT_REPORT.md](./BALLBYAI_PRODUCTION_DEPLOYMENT_REPORT.md). The application is **not ready for competition** until the hosted services and live-site checks listed there are verified.

## Database migrations

The backend uses Alembic for production schema changes. Start with an empty database and run:

```powershell
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
```

Development mode retains the configured SQLite database and `create_all` behavior for new tables; `create_all` does not add columns to existing tables, so run `alembic upgrade head` after an application schema update. The initial migration is idempotent for tables from the prior SQLite schema and creates the new session/audit tables without replacing existing records. Back up any database before migration. Downgrading the initial schema drops its tables and is destructive; only test downgrade procedures against a disposable database. Use forward migrations for production rollback.

Production requires `ENVIRONMENT=production`, a strong `JWT_SECRET`, PostgreSQL in `DATABASE_URL`, reachable Redis in `REDIS_URL`, an HTTPS `APP_PUBLIC_URL`, and HTTPS-only `CORS_ORIGINS`. Terminate TLS at a trusted reverse proxy and set a deployment-specific `CONTENT_SECURITY_POLICY`. Production startup requires Redis Pub/Sub. Keep one backend worker until both shared broadcasts and provider polling/cache behavior are verified against the actual deployment Redis; the provider synchronization cache/refresh coordination is still process-local.

Authentication uses a seven-day `HttpOnly` session cookie (not a JavaScript-readable token). Cookie-authenticated write requests must include an allowed `Origin`; production cookies require HTTPS. Token-header requests are accepted only for valid, unexpired tokens carrying a revocable `jti`; signup/login no longer return token values in JSON. The frontend clears any legacy localStorage token and uses cookies.

## External data and AI integrations

The match provider is Cricket Data (formerly CricAPI). Review current plan coverage and terms before commercial use:

- [Cricket Data API](https://cricketdata.org/)
- [Cricket Data API usage guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx)

Set `CRICKET_API_KEY` in `backend/.env`; it is backend-only and ignored by Git. `GET /api/cricket/provider` reports configuration status without revealing the key. The backend polls Cricket Data's `matches` catalog, classifies live/upcoming/completed statuses, caches responses by freshness, and broadcasts changed provider snapshots over `/ws/cricket`. Provider availability and fields depend on the account plan; unavailable scorecards and ball-by-ball data are disclosed rather than fabricated.

AI uses the server-side Google Gemini `generateContent` API. Configure `AI_PROVIDER=gemini`, `AI_ENABLED=true`, `GEMINI_API_KEY`, and `AI_MODEL` in `backend/.env`. Gemini keys are sent only in a backend request header and are never exposed to React. The supplied Cloud project identifier is not used as a key. When AI is disabled, Ask the Match uses deterministic demo rules and labels those answers as `rule_based`.

## One-time admin bootstrap

Create a fan account through normal signup first. Set a random, one-time `ADMIN_BOOTSTRAP_TOKEN` in the backend environment, then run from the backend directory:

```powershell
..\.venv\Scripts\python.exe -m app.cli bootstrap-admin user@example.com
```

The command prompts for the token without echoing it, grants admin to the existing account only if no admin exists, records the action, and instructs the operator to remove the token. Never expose the bootstrap token through a public endpoint, source control, or terminal command arguments.

## Provider API endpoints

- `GET /api/cricket/provider`: provider/key configuration status.
- `GET /api/cricket/matches`: current provider matches, or a clear provider error.
- `GET /api/cricket/matches/{provider_match_id}`: provider match details.
- `GET /api/cricket/matches/{provider_match_id}/scorecard`: provider scorecard payload.
- `GET /api/matches/{match_id}/scorecard`: statistics computed from locally stored deliveries.
- `POST /api/matches/{match_id}/analysis`: server-side AI commentary, summary, analysis, player performance, or match-situation explanation.

The `/api/matches/demo` record remains a synthetic simulator fixture and is explicitly labelled `DEMO`; it is not joined to the external provider match list.

## Docker services

```powershell
docker compose up -d postgres redis
```

Set `DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@localhost:5432/ballbyai` in `.env`, replacing `USER` and `PASSWORD` with your local PostgreSQL credentials, then restart the backend.
