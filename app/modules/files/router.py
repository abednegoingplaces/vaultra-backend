import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import RateLimit
from app.core.security import get_current_user
from app.modules.auth.models import User
from app.modules.files.models import File
from app.modules.files.schemas import (
    DownloadResponse,
    FileListResponse,
    FileOut,
    RequestUploadBody,
    RequestUploadResponse,
)
from app.modules.files.service import (
    build_storage_key,
    delete_storage_object,
    detect_category,
    generate_presigned_get_url,
    generate_presigned_put_url,
    get_storage_client,
    purge_stale_pending,
)

router = APIRouter(prefix="/files", tags=["files"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_user_file(
    file_id: uuid.UUID, user: User, db: Session
) -> File:
    """Fetch a file row owned by the given user, or raise 404."""
    file_row = (
        db.query(File)
        .filter(File.id == file_id, File.user_id == user.id)
        .first()
    )
    if not file_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )
    return file_row


# ---------------------------------------------------------------------------
# POST /files/request-upload
# ---------------------------------------------------------------------------


@router.post(
    "/request-upload",
    response_model=RequestUploadResponse,
    status_code=201,
    dependencies=[Depends(RateLimit("upload", 30, 300))],
)
def request_upload(
    body: RequestUploadBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Validate the upload request, write a pending file row, and return a
    presigned PUT URL so the browser can upload directly to B2.
    """
    purge_stale_pending(db)

    # --- Validate file size ---
    if body.size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File size must be greater than zero",
        )
    if body.size_bytes > settings.MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_FILE_SIZE_BYTES} bytes",
        )

    # --- Validate content type (reject empty / obviously bad types) ---
    if not body.content_type or "/" not in body.content_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid content type",
        )

    # --- Derive category & build storage key ---
    category = detect_category(body.content_type)
    storage_key = build_storage_key(current_user.id, body.filename)

    # --- Generate presigned PUT URL ---
    upload_url = generate_presigned_put_url(storage_key, body.content_type)

    # --- Persist file metadata (status: pending) ---
    file_row = File(
        user_id=current_user.id,
        filename=body.filename,
        size_bytes=body.size_bytes,
        content_type=body.content_type,
        category=category,
        storage_key=storage_key,
        status="pending",
    )
    db.add(file_row)
    db.commit()
    db.refresh(file_row)

    return RequestUploadResponse(
        file_id=file_row.id,
        upload_url=upload_url,
        category=category,
    )


# ---------------------------------------------------------------------------
# POST /files/{file_id}/confirm
# ---------------------------------------------------------------------------


@router.post("/{file_id}/confirm", response_model=FileOut)
def confirm_upload(
    file_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Confirm that the client has finished uploading to B2.
    Verifies the object exists in the bucket, then flips status to 'uploaded'.
    """
    file_row = _get_user_file(file_id, current_user, db)

    if file_row.status == "uploaded":
        return FileOut.model_validate(file_row)

    from botocore.exceptions import ClientError
    client = get_storage_client()
    try:
        head = client.head_object(
            Bucket=settings.B2_BUCKET,
            Key=file_row.storage_key,
        )
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code")
        if error_code in ("404", "NoSuchKey"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Object not found in storage — upload may not have completed",
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not verify object in storage",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not verify object in storage",
        )

    # The presigned URL doesn't limit how many bytes the browser sends, so
    # check the real size. If it isn't what was requested, throw it away.
    actual_size = head.get("ContentLength")
    if actual_size != file_row.size_bytes:
        try:
            delete_storage_object(file_row.storage_key)
        except Exception:
            pass
        db.delete(file_row)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file size does not match the size you requested. Please upload again.",
        )

    file_row.status = "uploaded"
    db.commit()
    db.refresh(file_row)

    return FileOut.model_validate(file_row)


# ---------------------------------------------------------------------------
# GET /files
# ---------------------------------------------------------------------------

_ALLOWED_SORT_FIELDS = {"created_at", "filename", "size_bytes"}


@router.get("", response_model=FileListResponse)
def list_files(
    category: Optional[str] = Query(None, description="Filter by category"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_order: str = Query("desc", description="asc or desc"),
    limit: int = Query(20, ge=1, le=100, description="Page size"),
    offset: int = Query(0, ge=0, description="Offset"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List the current user's files with optional filtering, sorting, and pagination."""

    query = db.query(File).filter(File.user_id == current_user.id)

    # Filter by category
    if category:
        query = query.filter(File.category == category)

    # Total count (before pagination)
    total = query.count()

    # Sort
    sort_field = sort_by if sort_by in _ALLOWED_SORT_FIELDS else "created_at"
    column = getattr(File, sort_field)
    if sort_order == "asc":
        query = query.order_by(column.asc())
    else:
        query = query.order_by(column.desc())

    # Paginate
    files = query.offset(offset).limit(limit).all()

    return FileListResponse(
        files=[FileOut.model_validate(f) for f in files],
        total=total,
        limit=limit,
        offset=offset,
    )


# ---------------------------------------------------------------------------
# GET /files/{file_id}/download
# ---------------------------------------------------------------------------


@router.get("/{file_id}/download", response_model=DownloadResponse)
def download_file(
    file_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Generate a presigned GET URL for downloading a file from B2."""
    file_row = _get_user_file(file_id, current_user, db)

    if file_row.status != "uploaded":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File upload has not been confirmed yet",
        )

    download_url = generate_presigned_get_url(file_row.storage_key)

    return DownloadResponse(
        download_url=download_url,
        filename=file_row.filename,
        content_type=file_row.content_type,
    )


# ---------------------------------------------------------------------------
# DELETE /files/{file_id}
# ---------------------------------------------------------------------------


@router.delete("/{file_id}", status_code=204)
def delete_file(
    file_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a file from B2 storage and remove its database record."""
    file_row = _get_user_file(file_id, current_user, db)

    # Delete from B2 (best-effort — if already gone, that's fine)
    try:
        delete_storage_object(file_row.storage_key)
    except Exception:
        pass  # Object may already be deleted; proceed with DB cleanup

    db.delete(file_row)
    db.commit()
