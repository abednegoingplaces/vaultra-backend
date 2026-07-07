import re
import unicodedata
import uuid

import boto3
from botocore.config import Config

from app.core.config import settings

# ---------------------------------------------------------------------------
# B2 / S3 client — Backblaze B2 requires Signature V4 + path-style addressing
# ---------------------------------------------------------------------------


def get_storage_client():
    """Return a boto3 S3 client pointed at Backblaze B2."""
    return boto3.client(
        "s3",
        endpoint_url=settings.B2_ENDPOINT,
        aws_access_key_id=settings.B2_ACCESS_KEY,
        aws_secret_access_key=settings.B2_SECRET_KEY,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


# ---------------------------------------------------------------------------
# Presigned URLs
# ---------------------------------------------------------------------------


def generate_presigned_put_url(
    key: str,
    content_type: str,
    expires_in: int | None = None,
) -> str:
    """Generate a presigned PUT URL so the browser can upload directly to B2."""
    client = get_storage_client()
    return client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": settings.B2_BUCKET,
            "Key": key,
            "ContentType": content_type,
        },
        ExpiresIn=expires_in or settings.PRESIGNED_URL_EXPIRY,
    )


def generate_presigned_get_url(
    key: str,
    expires_in: int | None = None,
) -> str:
    """Generate a presigned GET URL for downloading / previewing a file."""
    client = get_storage_client()
    return client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.B2_BUCKET,
            "Key": key,
        },
        ExpiresIn=expires_in or settings.PRESIGNED_URL_EXPIRY,
    )


def delete_storage_object(key: str) -> None:
    """Delete an object from B2 by key."""
    client = get_storage_client()
    client.delete_object(Bucket=settings.B2_BUCKET, Key=key)


# ---------------------------------------------------------------------------
# Category detection
# ---------------------------------------------------------------------------

_DOCUMENT_TYPES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def detect_category(content_type: str) -> str:
    """Derive the file category from its MIME content-type."""
    if content_type.startswith("video/"):
        return "video"
    if content_type.startswith("image/"):
        return "photo"
    if content_type in _DOCUMENT_TYPES:
        return "document"
    return "other"


# ---------------------------------------------------------------------------
# Filename / key helpers
# ---------------------------------------------------------------------------


def sanitize_filename(filename: str) -> str:
    """Strip unsafe characters, collapse whitespace, and ensure a usable name."""
    name = unicodedata.normalize("NFKD", filename)
    name = re.sub(r"[^\w\s\-.]", "", name)
    name = re.sub(r"\s+", "_", name).strip("._")
    return name or "unnamed_file"


def build_storage_key(user_id: uuid.UUID, filename: str) -> str:
    """Build a unique, collision-free B2 object key."""
    safe_name = sanitize_filename(filename)
    unique_id = uuid.uuid4().hex[:12]
    return f"{user_id}/{unique_id}-{safe_name}"
