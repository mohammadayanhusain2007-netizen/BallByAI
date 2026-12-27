# BallByAI Competition Demo Guide

## Quick start

Open PowerShell in the project directory.

### 1. Start the backend

```powershell
.\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Verify:

```powershell
curl.exe http://127.0.0.1:8000/api/health
```

Expected response:

```json
{"status":"ok"}
```

### 2. Start the frontend

In a second PowerShell window:

```powershell
cd frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open:

```text
http://127.0.0.1:5173/
```

## Suggested demonstration sequence

1. Open the home page.
2. Explain that the green demo section is synthetic and separate from the provider section.
3. Open `Live` to show provider-state handling.
4. Open `Scorecard` to show demo innings and delivery-derived statistics.
5. Open `Predictions` and register or log in.
6. Submit a next-over prediction.
7. Open `Leaderboard`.
8. Open `Fan Chat`, register or log in, and post a message.
9. Open `Ask the Match` and submit a cricket question.
10. Open `Profile`, then log out and verify the session is revoked.

## Recommended demo account

Create a disposable account through the Profile page.

Use a strong example password only for the local demonstration.

Do not use real personal information or credentials.

## Environment requirements

Local development defaults to SQLite.

For provider and AI features, the backend environment supports:

- `CRICKET_API_KEY`
- `CRICKET_DATA_BASE_URL`
- `AI_PROVIDER`
- `AI_ENABLED`
- `GEMINI_API_KEY`
- `AI_MODEL`

The provider and AI keys must remain in `backend/.env` and must never be placed in the React frontend.

## Important demo wording

Use these phrases:

- “The demo scoreboard is synthetic simulator data.”
- “Official cricket data is displayed only when the configured CricketData account returns data.”
- “The AI answer is generated only from the match context supplied to Gemini.”
- “Provider quota or unavailable scorecard data is shown explicitly.”

Avoid claiming:

- That the demo simulator is a real live match
- That provider ball-by-ball data is available without verification
- That provider predictions are guaranteed
- That the application has passed a production security certification

## Verification commands

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q
cd frontend
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
```

## External blockers

Docker Desktop, PostgreSQL, Redis, production HTTPS, live provider entitlement, provider delivery events, and real-match settlement have not been verified in a live production environment.
