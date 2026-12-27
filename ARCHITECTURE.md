# Architecture

FastAPI owns persistence and match scoring. SQLAlchemy stores users, matches, innings, deliveries, predictions and chat. An asyncio simulator creates a demo delivery every three seconds, commits it, then broadcasts a sequence-numbered event. WebSocket clients replay missed deliveries from SQL, subscribe, and ignore duplicate sequences.

The React UI queries the backend for state and uses REST replay semantics plus live WebSocket updates. Argon2 hashes passwords and JWTs authorize users. Prediction and chat endpoints enforce server-side rules. Numerical Ask-the-Match answers are derived deterministically from database aggregates.
