# Signal Clone

A full-stack messaging application inspired by Signal’s everyday chat experience. It combines a Next.js client with a FastAPI service, persistent conversations, delivery state, group membership, and realtime updates.

> **Security note:** This project does not implement the Signal Protocol or real end-to-end encryption. The Settings privacy panel labels this status as simulated; that indicator provides no cryptographic protection.

![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![React](https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/ORM-SQLAlchemy-D71F00)
![Realtime](https://img.shields.io/badge/Realtime-WebSocket%20%7C%20Ably-3659E3)

## Live deployment

- **Frontend:** [signal-clone-frontend-three.vercel.app](https://signal-clone-frontend-three.vercel.app/) — the deployment loaded its login screen when checked on 2026-12-13.
- **Backend health:** [GET /health](https://signal-clone-backend.vercel.app/health) — returned `{"status":"ok"}` when checked on 2026-12-13.

The health route is a liveness response and does not query the database. These checks do not verify registration, login, durable database writes, messaging, or Ably delivery end to end.

## Overview

Signal Clone is a learning project for building a persistent, realtime messaging product across a browser client and an authenticated API. It addresses the common full-stack problem of keeping conversations, membership, message state, and live updates consistent across multiple users and devices.

Technical highlights include:

- A Next.js App Router frontend and FastAPI JSON API.
- SQLAlchemy models shared by local SQLite and a remote Turso/libSQL production connection.
- JWT-protected account and conversation operations with Argon2 password hashing.
- Local native WebSockets and production Ably channels behind one realtime provider boundary.
- Persistent message receipts, unread counts, reactions, reply references, edit history, and tombstone deletes.
- Bounded, text-only link previews fetched asynchronously with DNS and public-address checks.

This is an educational clone, not an official Signal client or a security-equivalent replacement.

## Features

| Area | Implemented behavior |
| --- | --- |
| Accounts | Registration, login, JWT access tokens, and authenticated API access. |
| Contacts and discovery | Search users and add, list, or remove contacts. |
| Direct messaging | Create one-to-one conversations, send messages, and fetch paginated history. |
| Groups | Create groups, update group details, manage members and roles, and leave groups. |
| Delivery and read state | Per-recipient receipts, delivered/read acknowledgements, aggregate group receipt summaries, and unread counts. |
| Reactions and replies | Persistent emoji reactions and quoted reply references/previews. |
| Message changes | Edit and delete your own messages; edits retain prior content and deletions become visible tombstones. |
| Conversation activity | Typing indicators and conversation-specific activity updates. |
| Realtime | Local authenticated WebSockets or production Ably publishing/subscriptions. The database remains authoritative and clients can resync from the API. |
| Appearance | Light, dark, and system themes plus browser-local conversation wallpaper choices. |
| Link previews | Text metadata previews for supported links; image thumbnails are not fetched or displayed. |
| Voice/video calls | **Coming Soon.** The buttons open an informational placeholder; no calls are made. |
| Stories | **Coming Soon.** The entry opens an informational placeholder; story creation and viewing are not implemented. |
| Linked devices | **Coming Soon.** Device pairing and session management are not implemented. |
| End-to-end encryption | Not implemented. The interface labels security as simulated; messages are not protected by Signal Protocol. |

File and media sharing are not currently exposed as a working user feature.

## Screenshots

Screenshots are not checked into this repository yet. Add real captures here when available; no preview URLs are fabricated.

<!-- Suggested captures: inbox and unread badges, a direct chat, a group chat, and Settings. -->

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 App Router, React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.12, FastAPI, Pydantic, Uvicorn |
| Persistence | SQLAlchemy ORM; SQLite locally; Turso/libSQL for the Vercel production configuration |
| Authentication | Argon2 password hashes and HS256 JWT bearer tokens |
| Realtime | Native FastAPI WebSockets locally; Ably in production |
| Tests | Python `unittest`; frontend ESLint and TypeScript checks |

The backend also uses `dnspython` for link-preview DNS checks and `psycopg` for the database dialect support present in the dependency set. The documented production database setup is Turso/libSQL.

## Architecture

The browser calls the FastAPI API with JSON and a bearer access token. FastAPI authorizes account and conversation operations, persists state through SQLAlchemy, and publishes realtime events after database changes. Local development uses WebSockets; production clients receive short-lived, subscribe-only Ably tokens. On reconnect, clients can fetch authoritative conversation history and unread counts from the API.

```mermaid
flowchart LR
    Browser[Next.js browser client]
    API[FastAPI API]
    ORM[SQLAlchemy]
    LocalDB[(Local SQLite)]
    Turso[(Turso libSQL)]
    WS[Authenticated local WebSockets]
    Ably[Ably channels]

    Browser -->|HTTPS JSON + JWT| API
    API --> ORM
    ORM -->|local development| LocalDB
    ORM -->|Vercel production| Turso
    Browser <-->|local realtime| WS
    WS <--> API
    API -->|publish events and issue scoped tokens| Ably
    Browser <-->|subscribe with short-lived token| Ably
```

### Authentication flow

1. The client submits registration or login credentials to `/api/auth`.
2. The API hashes passwords with Argon2 and issues a signed JWT after successful authentication.
3. The frontend sends the token as `Authorization: Bearer <token>` for authenticated API calls.
4. FastAPI dependencies validate the token and identify the active user. Conversation endpoints additionally check active membership before exposing or changing conversation data.

### Realtime and synchronization

For local development, the client connects to `/ws/inbox` for user-scoped activity and `/ws/chat/{conversation_id}` for an authorized conversation. When `REALTIME_PROVIDER=ably`, the API publishes to conversation or private inbox channels and issues tokens with subscribe-only capabilities limited to the authenticated user’s channels. Typing activity uses a separate transient channel. Realtime events keep clients current while connected; database-backed API reads repair missed events after reconnect.

## Project structure

```text
.
├── .env.example                 Backend environment template
├── frontend/
│   ├── .env.example             Frontend environment template
│   ├── src/app/                 Next.js routes, layouts, and global styles
│   ├── src/components/          Authentication, chat, groups, settings, and inbox UI
│   ├── src/hooks/               Realtime client hook
│   └── src/lib/                 API client and messenger API functions
└── backend/
    ├── index.py                 FastAPI application export used by the Vercel deployment
    ├── requirements.txt         Python dependencies
    ├── app/
    │   ├── api/                  Auth, user, contact, conversation, group, and message routes
    │   ├── core/                 Database, auth dependencies, realtime, and link previews
    │   ├── models/               SQLAlchemy tables and relationships
    │   ├── schemas/              API request and response models
    │   ├── db_setup.py           Explicit database init and upgrade commands
    │   └── main.py               FastAPI app and router registration
    └── tests/                    Backend API, model, security, migration, and feature tests
```

## Getting started

### Prerequisites

- Node.js and npm (the frontend lockfile is `frontend/package-lock.json`).
- Python 3.12 and pip.
- PowerShell for the commands below; equivalent shell commands can be used on other platforms.

### 1. Get the source

```powershell
$repositoryUrl = Read-Host "Repository URL"
git clone $repositoryUrl Signal-Clone
Set-Location Signal-Clone
```

### 2. Configure and start the frontend

```powershell
Copy-Item frontend/.env.example frontend/.env.local
Set-Location frontend
npm ci
npm run dev
```

Open <http://localhost:3000>. The default frontend API URL is `http://localhost:8000`.

### 3. Configure and start the backend

In a second PowerShell window, from the repository root:

```powershell
Copy-Item .env.example .env
py -m venv backend/.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated value in `.env` as `JWT_SECRET_KEY`. Keep `.env` private and use the same stable secret between restarts if existing JWT sessions should remain valid. Then initialize the local database and start the API:

```powershell
Push-Location backend
python -m app.db_setup init
uvicorn app.main:app --reload --env-file ../.env
```

The API health endpoint is <http://localhost:8000/health>. To stop Uvicorn, press `Ctrl+C`; then run `Pop-Location` to return to the repository root.

`init` is only for an empty database. For an existing database, back it up and run `python -m app.db_setup upgrade` from `backend` before starting the service. The upgrade command is explicit; FastAPI startup does not run migrations automatically.

## Environment variables

The repository includes a root `.env.example` for backend settings and `frontend/.env.example` for browser-visible frontend settings. The example files contain no credentials.

### Backend

| Variable | Required | Purpose |
| --- | --- | --- |
| `JWT_SECRET_KEY` | Yes for registration/login | Stable signing secret; use at least 32 random bytes. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | No | Access token lifetime; defaults to `30`. |
| `DATABASE_URL` | No locally; required for Vercel/Turso | Local default is SQLite at `./data/signal_messenger.db` relative to the backend working directory. On Vercel use a secure remote libSQL URL, for example `sqlite+libsql://your-db-name.turso.io?secure=true`. |
| `TURSO_AUTH_TOKEN` | For remote Turso | Private Turso database token, passed separately from the URL. |
| `CORS_ORIGINS` | No | Comma-separated allowed browser origins; the default is `http://localhost:3000`. |
| `REALTIME_PROVIDER` | No | `local` by default; set to `ably` for production Ably. Vercel requires `ably`. |
| `ABLY_API_KEY` | When using Ably | Private Ably key in `name:secret` format. Keep it on the backend; never prefix it with `NEXT_PUBLIC_`. |

### Frontend

| Variable | Required | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | No | Public FastAPI base URL; defaults to `http://localhost:8000`. Set it to the deployed HTTPS API origin in production. |
| `NEXT_PUBLIC_REALTIME_PROVIDER` | No | Leave unset for local WebSockets. Set to `ably` for the production Ably client. |

Only values intended for browser access should use the `NEXT_PUBLIC_` prefix. Do not put JWT signing keys, Turso tokens, or Ably API keys in frontend variables.

## API reference

All routes below are served by FastAPI. Except for health, registration, login, and FastAPI’s generated documentation routes, the listed HTTP operations require a valid JWT bearer token. Conversation and group access is also restricted to active members, with additional role checks for administrative group changes. Local WebSocket connections require an access token and active conversation membership where applicable.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health check. |
| `POST` | `/api/auth/register` | Create an account. |
| `POST` | `/api/auth/login` | Authenticate and return an access token. |
| `GET` | `/api/users/search?q=...` | Search registered users. |
| `GET`, `POST` | `/api/contacts` | List contacts or add a contact. |
| `DELETE` | `/api/contacts/{contact_id}` | Remove a contact. |
| `POST` | `/api/conversations/direct` | Create or retrieve a direct conversation. |
| `GET` | `/api/conversations` | List the current user’s conversations. |
| `GET` | `/api/conversations/{conversation_id}` | Read conversation details. |
| `GET` | `/api/conversations/{conversation_id}/members` | List conversation members. |
| `POST` | `/api/groups` | Create a group. |
| `GET`, `PATCH` | `/api/groups/{group_id}` | Read or update group details. |
| `GET`, `POST` | `/api/groups/{group_id}/members` | List or add group members. |
| `DELETE` | `/api/groups/{group_id}/members/{user_id}` | Remove a member or leave a group. |
| `PATCH` | `/api/groups/{group_id}/members/{user_id}/role` | Change a member role. |
| `GET` | `/api/conversations/{conversation_id}/messages` | Fetch paginated message history, including receipts, reactions, replies, and edit history. |
| `POST` | `/api/conversations/{conversation_id}/messages` | Send a message. |
| `PATCH`, `DELETE` | `/api/conversations/{conversation_id}/messages/{message_id}` | Edit or delete the caller’s message. |
| `POST`, `DELETE` | `/api/conversations/{conversation_id}/messages/{message_id}/reactions` | Add/change or remove the caller’s emoji reaction. |
| `POST` | `/api/conversations/{conversation_id}/messages/{message_id}/delivered` | Acknowledge delivery for the current recipient. |
| `POST` | `/api/conversations/{conversation_id}/read` | Acknowledge the conversation’s read cursor. |
| `GET` | `/api/conversations/unread-counts` | Fetch authoritative unread counts. |
| `POST` | `/api/conversations/{conversation_id}/typing` | Publish typing activity. |
| `GET` | `/api/realtime-token`, `/api/conversations/{conversation_id}/realtime-token` | Obtain scoped Ably subscription tokens. |
| WebSocket | `/ws/inbox`, `/ws/chat/{conversation_id}` | Local user inbox and conversation realtime connections. |
| `GET` | `/openapi.json`, `/docs`, `/docs/oauth2-redirect`, `/redoc` | FastAPI-generated schema and interactive documentation. |

FastAPI’s interactive API documentation is available at `/docs` when the backend is running.

## Database design

The schema has eight tables: `users`, `contacts`, `conversations`, `conversation_members`, `messages`, `message_receipts`, `reactions`, and `message_edits`. Groups are `conversations` rows with `conversation_type='group'`; they do not use a separate group table. Direct conversation pairs use nullable canonical low/high user foreign keys with a unique pair constraint. Group membership rows retain join/leave history. Message receipts and reactions are unique per message and recipient/user respectively; the sender is not given a recipient receipt.

```mermaid
erDiagram
    USERS ||--o{ CONTACTS : owns
    USERS ||--o{ CONTACTS : appears_as
    USERS ||--o{ CONVERSATIONS : creates
    USERS o|--o{ CONVERSATIONS : direct_low_user
    USERS o|--o{ CONVERSATIONS : direct_high_user
    USERS ||--o{ CONVERSATION_MEMBERS : joins
    CONVERSATIONS ||--o{ CONVERSATION_MEMBERS : contains
    CONVERSATIONS ||--o{ MESSAGES : has
    USERS ||--o{ MESSAGES : sends
    MESSAGES ||--o{ MESSAGE_RECEIPTS : tracks
    USERS ||--o{ MESSAGE_RECEIPTS : receives
    MESSAGES ||--o{ REACTIONS : has
    USERS ||--o{ REACTIONS : adds
    MESSAGES ||--o{ MESSAGE_EDITS : records
    USERS ||--o{ MESSAGE_EDITS : edits
    MESSAGES o|--o{ MESSAGES : replies_to

    USERS {
        int id PK
        string username UK
        string phone_number UK
        string display_name
        string password_hash
        string avatar_url
        datetime created_at
    }
    CONTACTS {
        int id PK
        int owner_id FK
        int contact_user_id FK
        datetime created_at
    }
    CONVERSATIONS {
        int id PK
        string conversation_type
        string group_name
        string description
        string avatar_url
        int creator_id FK
        int direct_user_low_id FK
        int direct_user_high_id FK
        datetime created_at
        datetime updated_at
    }
    CONVERSATION_MEMBERS {
        int id PK
        int conversation_id FK
        int user_id FK
        string role
        datetime joined_at
        datetime left_at
    }
    MESSAGES {
        int id PK
        int conversation_id FK
        int sender_id FK
        int reply_to_message_id FK
        text content
        json link_preview
        int edit_count
        int reaction_version
        string client_message_id
        string message_type
        datetime created_at
        datetime edited_at
        datetime deleted_at
    }
    MESSAGE_RECEIPTS {
        int id PK
        int message_id FK
        int recipient_id FK
        string status
        datetime sent_at
        datetime delivered_at
        datetime read_at
    }
    REACTIONS {
        int id PK
        int message_id FK
        int user_id FK
        string emoji
        datetime created_at
    }
    MESSAGE_EDITS {
        int id PK
        int message_id FK
        int editor_id FK
        text previous_content
        datetime edited_at
    }
```

## Testing

Backend tests use Python’s built-in `unittest` framework. From `backend`:

```powershell
python -m compileall -q app tests
python -m unittest discover -s tests -v
```

The checked-in modules are `test_api_resources.py`, `test_database.py`, `test_database_setup.py`, `test_dependencies.py`, `test_groups.py`, `test_message_activity.py`, `test_message_features.py`, `test_message_reactions.py`, `test_messages.py`, `test_models.py`, `test_registration.py`, `test_security.py`, and `test_turso_database.py`. Together they cover authentication, database setup, API resources, group and direct messaging, receipts, unread counts, reactions, link previews, and realtime. Local libSQL dialect tests are skipped unless the supported driver is installed on Linux or macOS. Remote Turso tests require `TURSO_TEST_DATABASE_URL` and `TURSO_TEST_AUTH_TOKEN` and a dedicated empty test database; they initialize and drop schema objects, so do not point them at production.

Frontend checks from `frontend`:

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

These are the configured package scripts and test discovery commands. Listing them does not indicate that they have passed in the current environment.

## Deployment

### Frontend on Vercel

Create a Vercel project with `frontend` as its Root Directory and the Next.js framework preset. The frontend package’s production build command is `npm run build` (`next build --webpack`). Configure:

- `NEXT_PUBLIC_API_URL` with the public HTTPS origin of the FastAPI service.
- `NEXT_PUBLIC_REALTIME_PROVIDER=ably` when the backend is configured for Ably.

The API origin must allow the exact frontend origin in backend `CORS_ORIGINS`.

### Backend and Turso/libSQL

The FastAPI serverless entry point in this checkout is `backend/index.py`, which exports the app from `app.main`. `backend/app/main.py` registers the API routers and the `GET /health` route. The supplied Vercel backend deployment responded successfully at the health URL above when checked on 2026-12-13. This verifies HTTP function reachability only: the handler returns a constant status and does not check database connectivity, authentication, messaging, or realtime.

No backend `vercel.json` is checked into this repository; the live URL shows that the supplied Vercel project has a working function configuration, but project-level settings are outside this checkout. The database configuration accepts local SQLite during development and requires a remote secure libSQL connection on Vercel. Configure `DATABASE_URL=sqlite+libsql://<database-host>?secure=true` and private `TURSO_AUTH_TOKEN`; the database layer rejects local/ephemeral SQLite on Vercel rather than silently falling back. `sqlalchemy-libsql==0.2.0` is installed on Linux and macOS by the requirements marker, matching the supported production runtime. Local development continues to use ordinary SQLite by default.

Database setup is explicit, not automatic:

- For a new, empty database, set the target database environment variables and run `python -m app.db_setup init` from `backend`.
- For an existing database, take a backup and run `python -m app.db_setup upgrade` before serving traffic.
- Never run `init` on a non-empty database. Review upgrade output, especially any duplicate legacy direct conversations reported for manual resolution.

The setup utility supports SQLite-compatible databases and contains a PostgreSQL-specific upgrade path, but the documented Vercel production configuration is Turso/libSQL. Remote Turso tests exercise connection/CRUD, schema initialization, and legacy migration when explicitly enabled against a dedicated empty test database. No production database migration or authenticated end-to-end flow is verified by the public health check.

### Ably production realtime

Configure backend `REALTIME_PROVIDER=ably` and a private backend `ABLY_API_KEY`. Set frontend `NEXT_PUBLIC_REALTIME_PROVIDER=ably`. Authenticated token routes check active membership: `/api/realtime-token` includes only the user’s active conversations, while `/api/conversations/{conversation_id}/realtime-token` checks membership in that conversation. Tokens are HS256-signed using the private Ably key, identify the client as the user ID, expire after one hour, and grant `subscribe` only—no publish or history capability—to `user:{user_id}:inbox` and, for each active conversation, `conversation:{conversation_id}` plus `conversation:{conversation_id}:activity`. The membership list is checked when issuing the token; group member removal also attempts Ably token revocation, which requires suitable permission on the Ably API key. Local `/ws` routes close on Vercel; serverless production realtime uses Ably. The database remains the source of truth when realtime events are missed.

## Security and limitations

- Passwords are hashed with Argon2; authenticated API calls use signed JWT bearer tokens.
- Conversation and group APIs check membership, and group administration checks the member’s role.
- Turso and Ably credentials belong only in private backend environment variables. Never publish them through frontend `NEXT_PUBLIC_*` variables or commit `.env` files.
- Link preview requests are limited to HTTP/HTTPS, reject non-public resolved IP addresses and redirects, pin connections to validated DNS results, preserve TLS verification, and bound fetch time and response size. Preview fetching is best-effort background work, not a durable queue.
- The project does **not** implement end-to-end encryption, the Signal Protocol, device key verification, or Signal’s security guarantees. “Simulated only” UI text is informational; it does not encrypt messages.
- Voice/video calls, Stories, and Linked Devices are visible placeholders. Media upload, pairing, session management, and calling are not implemented.
- The frontend login screen and backend health route were reachable at the supplied URLs on 2026-12-13. Authenticated production behavior, Turso persistence/migrations, CORS for real browser requests, and Ably event delivery have not been exercised end to end.

## Future improvements

1. Design, implement, and independently review a real end-to-end encryption protocol before making security claims.
2. Implement voice and video calling with an appropriate realtime media service.
3. Build Stories creation, viewing, and expiration.
4. Add linked-device pairing and secure session management.
5. Add secure media sharing and a durable background job mechanism for optional link-preview work.
6. Complete production deployment validation and automate migrations for the chosen hosting workflow.

## Contributing

1. Open an issue or discussion describing the proposed change.
2. Keep changes focused and preserve existing API, database, and realtime behavior.
3. Add or update tests for behavior changes and document configuration changes.
4. Run the backend test suite and frontend lint, TypeScript, and production build checks before submitting a pull request.
5. Never include secrets, production database data, or private user content in a change.

## License

No license has been specified in this repository. All rights are reserved unless the project owner adds a license.
