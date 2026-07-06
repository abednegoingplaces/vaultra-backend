from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class RequestUploadBody(BaseModel):
    filename: str
    size_bytes: int
    content_type: str


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class RequestUploadResponse(BaseModel):
    file_id: UUID
    upload_url: str
    category: str


class FileOut(BaseModel):
    id: UUID
    filename: str
    size_bytes: int
    content_type: str
    category: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FileListResponse(BaseModel):
    files: list[FileOut]
    total: int
    limit: int
    offset: int


class DownloadResponse(BaseModel):
    download_url: str
    filename: str
    content_type: str
