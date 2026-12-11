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
$env:CORS_ORIGINS = "http://localhost:3000"
uvicorn app.main:app --reload --app-dir backend
```

The backend health endpoint is <http://localhost:8000/health>.

The root `.env.example` documents the CORS setting for environments that load `.env` files.
