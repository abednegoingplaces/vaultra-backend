# Vaultra Backend

Multi-user private file storage API. FastAPI + Neon Postgres + Backblaze B2.

Files upload directly from the browser to B2 via presigned URLs — the backend never touches file bytes.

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

4. **Run the dev server:**
   ```bash
   uvicorn app.main:app --reload
   ```

5. **Explore the API:**
   Open [http://localhost:8000/docs](http://localhost:8000/docs)

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Service + DB status |
| POST | `/auth/signup` | Create account |
| POST | `/auth/login` | Get JWT |
| GET | `/auth/me` | Current user info |
| POST | `/files/request-upload` | Get presigned B2 upload URL |
| POST | `/files/{file_id}/confirm` | Confirm upload completed |
| GET | `/files` | List user files |
| GET | `/files/{file_id}/download` | Get presigned download URL |
| DELETE | `/files/{file_id}` | Delete a file |

## Environment Variables

See [`.env.example`](.env.example) for the full list.
