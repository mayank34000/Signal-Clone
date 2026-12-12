# Signal Messenger Clone

A learning project that recreates the core user experience of Signal Messenger.

## Technology stack

- Frontend: Next.js, TypeScript, Tailwind CSS, and ESLint
- Backend: Python, FastAPI, and SQLAlchemy
- Local database: SQLite
- Real-time communication: native WebSockets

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
