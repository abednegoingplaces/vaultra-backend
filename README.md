# Vaultra Backend

**Live API:** https://vaultra-backend-3myk.onrender.com ([docs](https://vaultra-backend-3myk.onrender.com/docs)) · **Frontend:** [vaultra-frontend](https://github.com/abednegoingplaces/vaultra-frontend)

Multi-user private file storage API. FastAPI + Neon Postgres + Backblaze B2.

Files upload directly from the browser to B2 via presigned URLs, so the backend never touches file bytes.

![tests](https://github.com/abednegoingplaces/vaultra-backend/actions/workflows/tests.yml/badge.svg)

## Tech stack

| Part | Tool | Why |
| --- | --- | --- |
| API | **FastAPI** (Python 3.13) | Fast to write, automatic docs at `/docs` |
| Database | **PostgreSQL** on **Neon**, through **SQLAlchemy** | Stores users and file records |
| Migrations | **Alembic** | Creates and changes tables safely |
| File storage | **Backblaze B2** (S3-compatible, via `boto3`) | Cheap storage; the browser uploads straight to it |
| Auth | **JWT** (`python-jose`) + **bcrypt** passwords | Stateless login |
| Tests | **pytest** + **moto** (fake S3) + SQLite | Run anywhere, never touch real storage |

## How an upload works

```
browser --(1) POST /files/request-upload--> API  (checks size/type, saves a "pending" row, returns a presigned URL)
browser --(2) PUT the file bytes----------> B2   (direct, the API never sees the file)
browser --(3) POST /files/{id}/confirm----> API  (checks the file is in B2 and the size matches, marks it "uploaded")
```

## Folder map

```
app/
  main.py            # creates the app, CORS, error format
  core/              # shared: settings, database, JWT/passwords, rate limits, /health
  modules/auth/      # users: signup, login, /auth/me
  modules/files/     # file records, B2 presigned URLs, categories
alembic/versions/    # database migrations
tests/               # pytest tests
docs/ARCHITECTURE.md # why it's laid out this way + roadmap
```

## Setup

1. **Create a virtual environment:**
   ```bash
   python -m venv venv
   venv\Scripts\activate        # Windows
   # source venv/bin/activate   # macOS/Linux
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment:**
   ```bash
   cp .env.example .env
   ```
   Fill in your Neon database URL, JWT secret, and Backblaze B2 credentials.

4. **Create the tables:**
   ```bash
   alembic upgrade head
   ```

5. **Run the dev server:**
   ```bash
   uvicorn app.main:app --reload
   ```

6. **Explore the API:**
   Open [http://localhost:8000/docs](http://localhost:8000/docs)

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Service + DB status |
| POST | `/auth/signup` | Create account |
| POST | `/auth/login` | Get JWT |
| GET | `/auth/me` | Current user info |
| DELETE | `/auth/me` | Delete the account and all its files |
| POST | `/files/request-upload` | Get presigned B2 upload URL |
| POST | `/files/{file_id}/confirm` | Confirm upload completed |
| GET | `/files` | List user files |
| GET | `/files/{file_id}/download` | Get presigned download URL |
| DELETE | `/files/{file_id}` | Delete a file |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a temporary SQLite database and a fake B2 bucket, so no `.env` is needed. GitHub Actions runs them on every push.

Uploads that are requested but never confirmed are deleted (row and B2 object) about an hour after their upload URL expires.

## Changing the database

Edit a model in `app/modules/*/models.py`, then:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

## Rate limits

Per IP address (taken from the right end of `X-Forwarded-For`, which the proxies append to; `TRUSTED_PROXY_HOPS` is 3 on Render): signup 5 per hour, login 10 per 5 minutes, upload requests 30 per 5 minutes. Going over returns `429` with a `Retry-After` header.

## Environment Variables

See [`.env.example`](.env.example) for the full list.

## Deploying (Render)

| Setting | Value |
| --- | --- |
| Build command | `pip install -r requirements.txt` |
| Start command | `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Env vars | everything in `.env.example`, plus `TRUSTED_PROXY_HOPS=3` and `MAX_FILE_SIZE_BYTES=104857600` (100 MB) |

Keep one worker: the rate limits are stored in memory. The B2 bucket needs CORS rules allowing `PUT`/`GET` from the frontend's address.
