"""
Test setup.

- Database: a throwaway SQLite file, built with the real Alembic migrations.
- Storage: Backblaze B2 is faked with moto, so tests never touch a real bucket.
- Settings are set here, before the app is imported, so .env is never used.
"""

import os
import tempfile
from pathlib import Path

_tmp_dir = tempfile.mkdtemp(prefix="vaultra-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_dir, 'test.db').as_posix()}"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["B2_ACCESS_KEY"] = "test"
os.environ["B2_SECRET_KEY"] = "test"
os.environ["B2_BUCKET"] = "vaultra-test"
os.environ["B2_ENDPOINT"] = "https://s3.us-east-1.amazonaws.com"
os.environ["MAX_FILE_SIZE_BYTES"] = "1000"
os.environ["AWS_DEFAULT_REGION"] = "us-east-1"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from moto import mock_aws  # noqa: E402

from app.core.database import Base, engine  # noqa: E402
from app.core.rate_limit import reset_rate_limits  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.files.service import get_storage_client  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    """Build the schema once, using the real migrations."""
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_state():
    """Empty every table and reset rate limits before each test."""
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    reset_rate_limits()
    yield


@pytest.fixture
def storage():
    """A fake B2 bucket."""
    with mock_aws():
        client = get_storage_client()
        client.create_bucket(Bucket=os.environ["B2_BUCKET"])
        yield client


@pytest.fixture
def client():
    return TestClient(app)


def signup(client, email="abeddy@example.com", password="supersecret"):
    res = client.post("/auth/signup", json={"email": email, "password": password})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return signup(client)
