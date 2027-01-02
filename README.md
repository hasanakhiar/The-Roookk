# The Roook

OTB chess live board capture, 2D spectating, and tournament management — SWE 4506 Team 14.

## Repo Layout

- `code/api/` — FastAPI backend (SQLAlchemy, Alembic, `python-chess`, WebSockets)
- `code/web/` — Next.js App Router frontend (TypeScript, `react-chessboard`, `chess.js`)
- `code/docker-compose.yml` — PostgreSQL 16 (plus optional `full` profile for `api` and `web`)
- `doc/` — Project documentation (`proposal.pdf`, `er-diagram.png`)

## Running with Docker

### Option A — Full Stack in Docker (`--profile full`)
Run PostgreSQL, FastAPI, and Next.js together with no local Python/Node setup:
```bash
cd code
cp .env.example .env           # Windows cmd/PowerShell: copy .env.example .env
docker compose --profile full up --build -d
```
One-time database migration and seed:
```bash
docker compose exec api uv run alembic upgrade head
docker compose exec api uv run python -m scripts.seed
```
- Frontend: `http://localhost:3000`
- Backend Swagger UI: `http://localhost:8000/docs`
- Stop containers: `docker compose --profile full down`

### Option B — Postgres in Docker + Local Hot-Reload (Recommended for Dev)
1. **Start PostgreSQL**
   ```bash
   cd code && cp .env.example .env && docker compose up -d
   ```
   *(Windows cmd/PowerShell: `copy .env.example .env`)*
2. **Backend (FastAPI)**
   ```bash
   cd code/api
   uv sync                      # or: pip install -r requirements.txt
   uv run alembic upgrade head
   uv run python -m scripts.seed
   uv run uvicorn app.main:app --reload
   ```
   Swagger UI: `http://localhost:8000/docs`
3. **Frontend (Next.js)**
   ```bash
   cd code/web && cp .env.example .env.local && npm install && npm run dev
   ```
   *(Frontend `NEXT_PUBLIC_*` vars live in `code/web/.env.local`, not `code/.env`.)*
   App: `http://localhost:3000`

### Common Notes (Port Conflicts & LAN Phone Testing)
- **Port `5432` already in use:** If a local PostgreSQL service is running, set `POSTGRES_PORT=5433` in `code/.env` and update the port in `DATABASE_URL` to `5433`.
- **Testing from a phone on the same Wi-Fi:** Run FastAPI with `--host 0.0.0.0`, add your frontend LAN origin to `CORS_ORIGINS` in `code/.env`, and point `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_WS_URL` in `code/web/.env.local` to your laptop's LAN IP.

### Tabletop Clock & Tournaments
- `/clock/demo` is a standalone two-player clock. `/clock/<match-id>` asks for a 6-digit PIN, then drives that match's live clock.
- `/tournaments` and `/tournaments/<id>` are public. Staff controls appear when `localStorage.roook_token` holds a staff JWT.
- Until `/login` is merged, print a token with `uv run python -m scripts.dev_token` (in `code/api`), then run `localStorage.setItem("roook_token", "<token>")` in the browser console and reload.

### Tests
```bash
cd code/api && uv run pytest     # SQLite; set TEST_DATABASE_URL to an empty *_test Postgres DB to include the locking tests
cd code/web && npm test          # clock logic (Node 22.18+)
```

## Branching & Notes

- `main` is the stable base; develop on `feat/<task>` branches (e.g. `feat/auth`, `feat/clock`, `feat/live-match-sync`).
- Never commit `.env` files or real secrets — update `code/.env.example` (or `code/web/.env.example`) when adding new variables.
- Full project overview and demo guide will be expanded on Day 4.
