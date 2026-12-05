# Architecture

Vaultra's backend is organized **by feature**, not by file type. Each domain
owns its own folder under `app/modules/` containing everything needed to
understand and change that feature — router, schemas, and (where relevant)
its own database model and service logic — instead of scattering related
code across separate top-level `routers/`, `schemas/`, and `services/`
folders.

This mirrors the structure used in [worldcupdna-backend](https://github.com/abednegoingplaces/worldcupdna-backend),
scaled down for a smaller app.

```
app/
  main.py                 # App entry point: creates FastAPI app, wires
                           # middleware, routers, and global exception handlers
  core/                   # Cross-cutting infrastructure shared by every module
    config.py             # Settings (env vars) via pydantic-settings
    database.py           # SQLAlchemy engine, session, Base, get_db dependency
    security.py           # JWT issue/decode, password hashing,
                           # get_current_user auth dependency
    health.py             # GET /health — belongs here since it checks
                           # infrastructure (DB), not a feature domain
  modules/
    auth/
      models.py           # User ORM model
      schemas.py          # Signup/login/token request & response shapes
      router.py           # POST /auth/signup, /auth/login, GET /auth/me
    files/
      models.py           # File ORM model
      schemas.py          # Upload/list/download request & response shapes
      service.py          # B2 storage client, presigned URLs, category
                           # detection, filename sanitization — the actual
                           # business logic, kept out of the router
      router.py           # POST /files/request-upload, /confirm,
                           # GET /files, /download, DELETE /files/{id}
```

## Why this split

- **A new dev (or you, in six months) can open one folder and understand one
  feature completely** — `app/modules/files/` has everything about files:
  what a file record looks like, what the API accepts/returns, and how it
  talks to storage. Nothing files-related lives outside that folder except
  the genuinely shared stuff (DB connection, auth).
- **Routers stay thin.** `files/router.py` handles HTTP concerns (status
  codes, request validation, ownership checks) and delegates actual work —
  presigned URL generation, category detection, key building — to
  `files/service.py`.
- **`core/` is intentionally small.** Only things every module needs
  (DB session, JWT/password logic, settings) live there. Anything
  feature-specific lives in that feature's module.

## Deliberate simplification vs. WorldCupDNA

WorldCupDNA splits `auth` and `users` into separate modules because it has
enough user-related surface area (profiles, admin actions, leaderboard
standings, etc.) to justify the separation. Vaultra's `User` model only
exists to authenticate and own files, so it lives inside `auth/models.py`
rather than a separate `users/` module — adding one here would be structure
for its own sake rather than something that earns its keep yet. If Vaultra
grows user-facing features beyond auth (profile settings, storage quotas,
etc.), splitting `users/` out at that point is a natural, low-risk move.

## Roadmap

The goal stays the same: multi-user private file storage, where files go
straight from the browser to Backblaze B2 through presigned URLs and each
user sees their own files sorted into categories (video, document, photo,
other). The steps to get there:

1. ✅ **Make the backend solid** (done 2026-12-05). Alembic migrations
   replace `create_all` on startup; 16 pytest tests cover auth and the file
   flow (B2 faked with `moto`); in-memory rate limits on signup, login and
   upload requests; confirm now checks the real uploaded size; uploads
   never confirmed are swept from B2 after the URL expires; passwords
   need 8+ characters.
2. ✅ **Deploy the backend** (done 2026-12-05, live at
   https://vaultra-backend-3myk.onrender.com). Render web service with a Neon database, like
   `footballdna-backend`. Add CORS rules on the B2 bucket so the browser can
   PUT to presigned URLs from the frontend's domain, and lower
   `MAX_FILE_SIZE_BYTES` for the public demo (B2 is free only up to 10 GB).
   Notes for this step:
   - Render's free plan has no pre-deploy command, so the start command
     runs the migrations: `alembic upgrade head && uvicorn app.main:app
     --host 0.0.0.0 --port $PORT`. The live Neon database is already
     stamped at `0001`.
   - Run a single uvicorn worker: the rate limits live in memory, per process.
   - `TRUSTED_PROXY_HOPS` is **3** on Render: the live `X-Forwarded-For`
     has the client's IP three entries from the right (checked with a fake
     header; the rate-limit log showed the real caller IP).
3. ✅ **Build the frontend** (done 2026-12-05) in `vaultra-frontend` (Next.js): sign up / log in,
   upload with a progress bar, and a dashboard with a tab per category,
   plus download and delete.
4. ✅ **Deploy the frontend** (done 2026-12-05, live at
   https://vaultra-frontend.vercel.app) on Vercel, point it at the Render API, and add
   the live link to the README and the GitHub profile.
