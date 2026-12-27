# BallByAI Dependency Audit

**Audit date:** 2026-12-26

## Python environment

- Python: 3.14.10
- Virtual environment: `.venv`
- Package manager: pip
- `pip check`: passed
- `pip-audit`: no known vulnerabilities found
- Backend compilation: passed

## Backend dependencies

Key dependencies include:

- FastAPI
- Uvicorn
- SQLAlchemy
- Alembic
- Pydantic Settings
- PyJWT
- Argon2
- HTTPX
- Redis
- Asyncpg
- AioSQLite
- pytest
- pytest-asyncio

No broken requirements or known vulnerable declared backend dependencies were found by the installed audit tools.

## Node.js environment

- Node.js: 24.16.0
- Package manager: npm
- Frontend lockfile: `frontend/package-lock.json`
- Lockfile remains present

## Frontend dependencies

Key dependencies include:

- React 19
- React Router
- TanStack Query
- Vite 8
- TailwindCSS
- Framer Motion
- Lucide React
- TypeScript
- Vitest
- Testing Library
- Oxlint

## npm verification

- Frontend tests: 8 passed
- Frontend lint: passed
- Frontend production build: passed
- npm audit: 0 vulnerabilities

## Dependency warning

The backend pytest run emits one Starlette TestClient deprecation warning recommending `httpx2`.

This warning does not break test or application startup and was not upgraded silently to an unrelated package version.

## Installation status

Dependencies are already installed in both the Python virtual environment and frontend `node_modules`.

No missing dependency or dependency-conflict issue required source changes during this audit.
