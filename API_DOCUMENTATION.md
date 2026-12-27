# API Documentation

Interactive Swagger and ReDoc are available at `/docs` and `/redoc`.

Core endpoints:

- `GET /api/health`
- `POST /api/auth/signup`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `POST /api/auth/logout`
- Signup/login set a seven-day `HttpOnly` session cookie; authentication tokens are not returned in JSON.
  Cookie-authenticated mutations require an allowed `Origin`; production cookies are `Secure` and `SameSite=None`.
- `GET /api/matches`
- `GET /api/matches/{id}`
- `GET /api/matches/{id}/scorecard`
- `GET /api/matches/{id}/balls?since=<seq>`
- `WS /ws?matchId=<id>&since=<seq>`
- `WS /ws/cricket?matchId=<provider_match_id>` (provider score/status snapshots)
- `POST /api/matches/{id}/predictions`
- `GET /api/matches/{id}/predictions` (authenticated history)
- `GET /api/matches/{id}/leaderboard`
- `POST /api/matches/{id}/chat`
- `GET /api/matches/{id}/chat`
- Chat messages are broadcast over `/ws` and the latest 50 messages replay on connect.
- `POST /api/matches/{id}/ask`
- `POST /api/matches/{id}/analysis` (requires a configured AI provider)
- `GET /api/cricket/provider`
- `GET /api/ai/provider` (reports Gemini enabled/configured state without key material)
- `GET /api/cricket/matches` (optional `?status=live|upcoming|completed`)
- `GET /api/cricket/matches/{provider_match_id}`
- `GET /api/cricket/matches/{provider_match_id}/scorecard`
- `GET /api/cricket/matches/{provider_match_id}/balls` (reports when provider ball-by-ball data is unavailable)
- `GET /api/cricket/players/{provider_player_id}`
- `POST /api/matches/{match_id}/prediction-insight` (Gemini outlook grounded in provider/stored stats; not a guaranteed outcome)
- `GET /api/admin/overview`
- `GET /api/admin/users`
- `PATCH /api/admin/users/{user_id}/role`
- `PATCH /api/admin/users/{user_id}/status` (`{"is_active": false}` deactivates; `true` reactivates)
- `GET /api/admin/matches`
- `GET /api/admin/chat`
- `DELETE /api/admin/chat/{message_id}`
- `GET /api/admin/predictions`
- `GET /api/admin/audit-logs`
- `POST /api/admin/matches/{id}/simulate` (admin only; demo fixture only)

The legacy `POST /api/matches/{id}/simulate` path remains protected for compatibility.
The `demo` match is synthetic and clearly identified by `isDemo`; it is not included in
the external Cricket Data provider results.

Ask/analysis requests are limited to 20 requests per client IP per minute. Cricket-provider
routes are limited to 60 requests per client IP per minute. Production rate limits and cross-worker WebSocket broadcasts use Redis. Production startup fails
if Redis Pub/Sub cannot be initialized; health reports unavailable if the listener later fails.
Cross-worker delivery is covered by a mocked Pub/Sub integration test but still requires runtime
verification against the deployment Redis service before scaling API workers.

Administrators can deactivate accounts without deleting their data. Deactivation invalidates the
user's existing sessions, including after a later reactivation; the user must sign in again.
An administrator cannot deactivate their own account or deactivate/demote the last active admin.
Chat-message deletion is permanent and should be confirmed by the operator before submitting it.
