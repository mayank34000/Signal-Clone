# Signal Messenger Clone

A learning project that recreates the core user experience of Signal Messenger.

## Technology stack

- Frontend: Next.js, TypeScript, Tailwind CSS, and ESLint
- Backend: Python, FastAPI, and SQLAlchemy
- Local database: SQLite
- Real-time communication: local WebSockets; Ably for serverless deployments

## Run locally

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>.

### Backend

From the project root, create and activate a virtual environment, then install dependencies:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1
pip install -r backend/requirements.txt
$signalJwtSecret = python -c "import secrets; print(secrets.token_urlsafe(32))"
Set-Content .env "JWT_SECRET_KEY=$signalJwtSecret`nCORS_ORIGINS=http://localhost:3000"
Push-Location backend
python -m app.db_setup init
uvicorn app.main:app --reload --env-file ../.env
Pop-Location
```

The backend health endpoint is <http://localhost:8000/health>.

Keep the same `JWT_SECRET_KEY` between backend restarts so existing sessions stay valid. The backend requires a secret of at least 32 bytes before it will register or log in users. For an existing database, run `python -m app.db_setup upgrade` from the `backend` directory instead of `init`.

If you start Uvicorn from inside `backend`, use `uvicorn app.main:app --reload --env-file ../.env` so it loads the root environment file.

## Group messaging

Create a group from **New group** in the conversation list and choose members from your contacts. The creator starts as an administrator. Administrators can edit the group name, description, and avatar URL; add contacts; and manage member roles. Any member can leave, and an administrator can remove members. Groups are limited to 100 active members and must retain at least one administrator. A former member can be added again, with their membership history retained.

The API is rooted at `/api/groups`: `POST` creates a group; `GET` and `PATCH /{group_id}` read or edit group details; `GET /{group_id}/members` lists active members; `POST /{group_id}/members` adds one; `DELETE /{group_id}/members/{user_id}` removes or leaves; and `PATCH /{group_id}/members/{user_id}/role` changes a role. The existing conversation message, history, receipt, typing, and unread endpoints also serve groups. Receipt summaries count each active recipient independently.

For an existing SQLite or PostgreSQL database, run `python -m app.db_setup upgrade` from `backend` before starting the app. This adds the group description and avatar columns and the membership lookup index idempotently. Fresh databases receive the current schema through `python -m app.db_setup init`.

## Realtime and Vercel deployment

Local development keeps the authenticated FastAPI WebSocket and SQLite database. Set `REALTIME_PROVIDER=local` (the default) and leave `NEXT_PUBLIC_REALTIME_PROVIDER` unset.

The local client keeps a user-scoped `/ws/inbox` connection for unread-count changes alongside its selected conversation socket, so messages arriving in other conversations can update the sidebar immediately.

For production, create separate Vercel projects with `frontend` and `backend` as their respective project roots. The backend exports FastAPI from `backend/index.py`; Vercel serves its HTTP endpoints as a Python Function. The native `/ws` route is deliberately closed on Vercel because a serverless function is not used as a persistent WebSocket host. Production clients use Ably subscriptions instead.

Configure the frontend project with:

- `NEXT_PUBLIC_API_URL`: the public base URL of the backend Vercel deployment, without a trailing slash.
- `NEXT_PUBLIC_REALTIME_PROVIDER=ably`.

Configure the backend project with:

- `DATABASE_URL`: a persistent PostgreSQL connection URL (SQLite is rejected on Vercel). A PostgreSQL URL is normalized to the installed `psycopg` driver.
- `JWT_SECRET_KEY`: a stable random secret of at least 32 bytes.
- `CORS_ORIGINS`: comma-separated frontend deployment origins.
- `REALTIME_PROVIDER=ably`.
- `ABLY_API_KEY`: a private Ably API key in `name:secret` form. Never add this value to a `NEXT_PUBLIC_*` variable.

Enable **revocable tokens** on the Ably API key. Removing a member invalidates their Ably client tokens so open subscriptions are disconnected; without that key permission, database membership is still removed but token invalidation returns an API error and requires operator correction.

Apply the schema to an existing database before serving traffic with `python -m app.db_setup upgrade` from the backend project root; for an empty database use `python -m app.db_setup init`. The upgrade safely backfills missing `sent` receipts for existing messages. Local SQLite migrations remain supported.

Ably subscriptions receive a short-lived token whose subscribe-only capability lists only the authenticated user's active conversation and activity channels, allowing inbox unread badges to update while another chat is selected. FastAPI performs authorization for token issuance, message writes, receipts, and typing events. SQL remains authoritative; clients reload history after reconnect. Typing uses a separate conversation activity channel and stops automatically in the UI after a short timeout. Do not enable Ably message persistence rules for `conversation:*:activity` channels; Ably's default transient retention is sufficient for connection recovery.

For local testing with Ably, set `ABLY_API_KEY` and `REALTIME_PROVIDER=ably` on the backend and `NEXT_PUBLIC_REALTIME_PROVIDER=ably` on the frontend. The local API still uses SQLite unless `DATABASE_URL` is configured.

Group membership and group messages are persisted in the existing conversation tables. Group messages create one receipt per active recipient, and the sender sees aggregate delivered/read counts. Ably clients subscribe only to active conversations plus their private inbox; local development uses the FastAPI WebSocket provider.
