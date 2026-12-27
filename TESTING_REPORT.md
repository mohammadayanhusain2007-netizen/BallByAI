# Testing Report

## Verified

- Frontend production build: passed.
- Backend module compilation: passed.
- Health endpoint: passed.
- Demo match retrieval: passed.
- Ball sequence replay: passed.
- Swagger UI: passed.
- ReDoc: passed.
- Signup and login: passed.
- Prediction submission: passed.
- Fan chat persistence and authenticated delivery: passed.
- Grounded Ask-the-Match run-rate answer: passed.
- WebSocket replay: passed for 10 and 50 concurrent clients in a smoke test.
- Signup/duplicate/account flow: passed.
- Chat persistence and history usernames: passed in browser.
- Ask-the-Match grounded answer: passed.
- Protected prediction/chat routes: passed, unauthenticated users redirect to profile.
- Logout: passed.
- Mobile 390px viewport: no horizontal overflow detected (`375px` document width inside `390px` viewport).
- Visual design QA: redesigned live scoreboard and navigation reviewed at desktop and mobile sizes; scorecard includes live delivery actors, and the recent-delivery table uses backend data.
- Responsive width sweep: 360px, 390px, 768px, 1024px, and 1440px; no horizontal overflow on the tested pages.
- Always-live lifecycle: passed; completed state recovered to live and advanced to a new innings.
- Automatic simulator: continuously persisted and broadcast deliveries.

## Environment status

PostgreSQL and Redis availability depend on Docker Desktop/local credentials. The application uses SQLite automatically for local development and documents the PostgreSQL switch.

## Competition audit run - 2026-12-26

### Automated results

| Check | Result |
|---|---|
| Backend compileall | PASS |
| Backend pytest | PASS - 40 tests passed |
| Backend pip check | PASS - no broken requirements |
| Backend pip-audit | PASS - no known vulnerabilities |
| Frontend Vitest | PASS - 8 tests passed |
| Frontend Oxlint | PASS |
| Frontend production build | PASS |
| npm audit | PASS - 0 vulnerabilities |

### Live local startup

| Check | Result |
|---|---|
| Backend Uvicorn at 127.0.0.1:8000 | PASS |
| Frontend Vite at 127.0.0.1:5173 | PASS |
| `GET /api/health` | PASS - HTTP 200 |
| Demo match API | PASS |
| Demo scorecard API | PASS |
| Provider status API | PASS |

### Browser workflows

| Workflow | Result |
|---|---|
| Route navigation | PASS - 9 routes rendered |
| 320 px route sweep | PASS - no overflow |
| 360 px profile view | PASS - document width matched viewport |
| Browser signup | PASS |
| Chat submission | PASS |
| Gemini Ask | PASS - AI-labelled demo response |
| Logout/session revocation | PASS |
| Password field clearing | PASS |

### External blockers

- Docker Desktop Linux daemon unavailable
- Compose production secret variables unavailable
- PostgreSQL runtime unavailable
- Redis runtime unavailable
- CricketData quota and delivery entitlements unverified
- Real provider WebSocket events and real prediction settlement unverified
