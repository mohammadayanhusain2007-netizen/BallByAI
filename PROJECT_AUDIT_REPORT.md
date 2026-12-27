# BallByAI Project Audit Report

**Audit date:** 2026-12-26
**Environment:** Windows 11, Python 3.14.10, Node.js 24.16.0, npm
**Application mode:** Local development with SQLite

## Overall status

**READY WITH MINOR LIMITATIONS**

The application starts successfully in local development, the frontend and backend communicate, core workflows were exercised in a real browser, and automated test/build/dependency checks pass. Production infrastructure and real provider data delivery still require external configuration.

## Issues found

| Count | Issue | Result |
|---:|---|---|
| 1 | Horizontal overflow at very narrow viewport | Fixed |
| 1 | Docker Desktop daemon unavailable | External blocker |
| 1 | Docker Compose production variables not supplied | Configuration blocker |
| 1 | PostgreSQL runtime not available | External blocker |
| 1 | Redis runtime not available | External blocker |
| 1 | CricketData quota/entitlements not verified | External blocker |
| 1 | Real provider ball-by-ball delivery not verified | External blocker |
| 1 | Real provider prediction settlement not verified | External blocker |
| 1 | Existing demo database contains archived innings beyond a normal demo lifecycle | Clearly labelled; no destructive reset performed |
| 1 | Supplied provider credentials require rotation before production | Security requirement |
| 1 | Starlette TestClient emitted a dependency deprecation warning | Minor; tests pass |

**Total issues found:** 11

**Issues fixed:** 1 source issue

**Remaining issues:** 10 external/documented limitations

## Verified architecture

- React 19 + TypeScript frontend
- Vite 8 development/build tool
- FastAPI backend
- SQLAlchemy async persistence
- SQLite development database
- PostgreSQL production target
- Redis production target
- Alembic migrations
- Cricket Data API adapter
- Google Gemini adapter
- WebSocket replay and broadcasts
- Docker Compose configuration

## Backend startup

The backend started successfully with Uvicorn on `127.0.0.1:8000`.

Verified:

- Health endpoint returns HTTP 200
- Demo match endpoint responds successfully
- Demo scorecard endpoint responds successfully
- Provider status endpoint responds successfully
- Alembic startup reports SQLite migration compatibility

## Frontend startup

The frontend started successfully with Vite on `127.0.0.1:5173`.

Verified:

- Main page returns HTTP 200
- Route navigation loads
- 320 px route sweep has no document overflow
- 360 px profile view has matched document/viewport width
- Production build succeeds

## Core browser workflows

- Browser signup succeeded
- Signed-in profile state appeared
- Chat message submission succeeded
- Gemini Ask request returned an AI-labelled answer
- Logout revoked the session
- Logout cleared the password field
- Protected routes redirected unauthenticated users to Profile

The first browser route sweep used HTTP 401 `/api/auth/me` calls for unauthenticated protected pages. These are expected authentication-state checks, not application crashes.

## Database status

- Existing SQLite database remains preserved
- No database reset or destructive cleanup was performed
- Alembic startup migration ran for SQLite
- Live SQLite API operations passed
- PostgreSQL runtime migration and persistence remain unverified

## Security status

- Passwords use Argon2
- Authentication uses HTTP-only cookies
- Session logout revokes tokens
- Cookie mutations require an allowed Origin
- CORS and security headers are configured
- Credentials were not added to source documentation
- Credentials found in the local backend environment file must be rotated before production
- No production security certification is claimed

## Competition demonstration status

The application is suitable for a local competition demonstration with the caveat that official provider data depends on valid account quota and entitlements.
