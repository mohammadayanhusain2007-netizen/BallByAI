# Bug Fix Report

## 1. Signup showed "Failed to fetch"
- **Bug:** Browser requests used incompatible host/origin combinations.
- **Root cause:** Frontend used `localhost:8000` while the browser and CORS used `127.0.0.1`.
- **Files:** `frontend/src/App.tsx`, `backend/app/config.py`
- **Fix:** Added both origins and made frontend API/WebSocket hosts origin-aware.
- **Verification:** Browser signup and login completed successfully.
- **Status:** FIXED

## 2. Corrupted authorization header
- **Bug:** API requests had malformed authorization header source.
- **Root cause:** Authorization header was replaced by an invalid literal.
- **File:** `frontend/src/App.tsx`
- **Fix:** Restored `Bearer ${token}` header construction.
- **Verification:** Frontend build passed and authenticated chat/prediction requests reached the backend.
- **Status:** FIXED

## 3. Wicket deliveries incorrectly scored runs
- **Bug:** A wicket outcome could receive six runs.
- **Root cause:** Simulator fallback branch treated wicket as a six.
- **File:** `backend/app/simulator/demo.py`
- **Fix:** Added an explicit wicket branch with zero runs and batsman runs.
- **Verification:** Source audit and compilation passed.
- **Status:** FIXED

## 4. Prediction window accepted arbitrary overs
- **Bug:** Users could submit predictions for over numbers that were not the next over.
- **Root cause:** Backend only rejected over numbers below the current over.
- **File:** `backend/app/routers/predictions.py`
- **Fix:** Require exact `current_over + 1` as the next-over prediction.
- **Verification:** Backend tests and browser prediction flow returned meaningful lock/validation responses.
- **Status:** FIXED

## 5. Chat history omitted usernames
- **Bug:** Loaded chat history did not identify each sender.
- **Root cause:** GET chat query returned only chat messages.
- **File:** `backend/app/routers/chat.py`
- **Fix:** Join chat messages to users and return names.
- **Verification:** Browser chat showed Demo Fan and Ayan messages with persistence.
- **Status:** FIXED

## 6. Demo match stopped after innings completion
- **Bug:** Match became completed and the simulator stopped.
- **Root cause:** Lifecycle had no restart/cycle after final innings.
- **File:** `backend/app/simulator/demo.py`
- **Fix:** Cycles completed demo matches into a fresh live innings while preserving match and sequence history.
- **Verification:** Match state returned `status: live` after restart and innings advanced.
- **Status:** FIXED

## 7. Persistent test-account conflicts
- **Bug:** Repeated test runs returned 409 for fixed test emails.
- **Root cause:** Tests reused persistent database accounts.
- **File:** `backend/app/tests/test_api.py`
- **Fix:** Use UUID-based isolated test emails.
- **Verification:** Backend suite now passes 4/4.
- **Status:** FIXED

## 8. Narrow mobile viewport overflow
- **Bug:** A 320 px browser viewport could show document width greater than the available viewport during some route renders.
- **Root cause:** `body` enforced `min-width: 320px`, and the shell did not constrain itself against viewport width.
- **Files:** `frontend/src/index.css`, `frontend/src/App.css`
- **Fix:** Removed the fixed body minimum width and added explicit shell/root width constraints and horizontal overflow protection.
- **Verification:** Frontend tests/build passed. Browser route checks passed at 320 px and 360 px, and the 360 px profile route matched viewport and document width.
- **Status:** FIXED

