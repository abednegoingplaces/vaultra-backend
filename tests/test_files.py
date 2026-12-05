import os

from tests.conftest import signup

BUCKET = os.environ["B2_BUCKET"]


def request_upload(client, auth, name="notes.pdf", size=5, content_type="application/pdf"):
    return client.post(
        "/files/request-upload",
        headers=auth,
        json={"filename": name, "size_bytes": size, "content_type": content_type},
    )


def key_of(client, auth, file_id):
    """Find the storage key for a file (the API never exposes it)."""
    from app.core.database import SessionLocal
    from app.modules.files.models import File

    with SessionLocal() as db:
        return db.get(File, __import__("uuid").UUID(file_id)).storage_key


def upload(client, auth, storage, body=b"hello", **kw):
    """Run the whole flow: request URL, put bytes in the bucket, confirm."""
    res = request_upload(client, auth, size=kw.pop("size", len(body)), **kw)
    assert res.status_code == 201, res.text
    file_id = res.json()["file_id"]
    storage.put_object(Bucket=BUCKET, Key=key_of(client, auth, file_id), Body=body)
    return file_id, client.post(f"/files/{file_id}/confirm", headers=auth)


def test_full_upload_flow(client, auth, storage):
    file_id, res = upload(client, auth, storage)
    assert res.status_code == 200
    assert res.json()["status"] == "uploaded"
    assert res.json()["category"] == "document"

    listing = client.get("/files", headers=auth).json()
    assert listing["total"] == 1

    download = client.get(f"/files/{file_id}/download", headers=auth)
    assert download.status_code == 200
    assert download.json()["download_url"].startswith("https://")


def test_category_detection(client, auth, storage):
    for name, ctype, expected in [
        ("a.mp4", "video/mp4", "video"),
        ("b.png", "image/png", "photo"),
        ("c.zip", "application/zip", "other"),
    ]:
        res = request_upload(client, auth, name=name, content_type=ctype)
        assert res.json()["category"] == expected

    photos = client.get("/files?category=photo", headers=auth).json()
    assert photos["total"] == 1


def test_confirm_fails_if_nothing_was_uploaded(client, auth, storage):
    file_id = request_upload(client, auth).json()["file_id"]
    res = client.post(f"/files/{file_id}/confirm", headers=auth)
    assert res.status_code == 400


def test_confirm_rejects_wrong_size_and_cleans_up(client, auth, storage):
    # Ask for 5 bytes, then upload 900
    file_id, res = upload(client, auth, storage, body=b"x" * 900, size=5)
    assert res.status_code == 400
    assert client.get("/files", headers=auth).json()["total"] == 0
    assert storage.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


def test_upload_size_limits(client, auth, storage):
    assert request_upload(client, auth, size=0).status_code == 400
    assert request_upload(client, auth, size=1001).status_code == 413


def test_bad_content_type(client, auth, storage):
    assert request_upload(client, auth, content_type="pdf").status_code == 400


def test_download_needs_confirmed_upload(client, auth, storage):
    file_id = request_upload(client, auth).json()["file_id"]
    assert client.get(f"/files/{file_id}/download", headers=auth).status_code == 400


def test_users_cannot_see_each_others_files(client, auth, storage):
    file_id, _ = upload(client, auth, storage)
    other = signup(client, "other@example.com")

    assert client.get("/files", headers=other).json()["total"] == 0
    assert client.get(f"/files/{file_id}/download", headers=other).status_code == 404
    assert client.delete(f"/files/{file_id}", headers=other).status_code == 404


def test_delete_removes_row_and_object(client, auth, storage):
    file_id, _ = upload(client, auth, storage)
    assert client.delete(f"/files/{file_id}", headers=auth).status_code == 204
    assert client.get("/files", headers=auth).json()["total"] == 0
    assert storage.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


def test_filename_is_sanitized_in_storage_key(client, auth, storage):
    file_id = request_upload(client, auth, name="../../etc/pass wd?.pdf").json()["file_id"]
    key = key_of(client, auth, file_id)
    assert ".." not in key
    assert key.endswith("etcpass_wd.pdf")


def test_unconfirmed_uploads_are_cleaned_up(client, auth, storage):
    """Request a slot, upload, never confirm: the next upload request removes it."""
    from datetime import datetime, timedelta, timezone

    from app.core.database import SessionLocal
    from app.modules.files.models import File

    file_id = request_upload(client, auth).json()["file_id"]
    key = key_of(client, auth, file_id)
    storage.put_object(Bucket=BUCKET, Key=key, Body=b"x" * 900)

    # A fresh pending upload must NOT be touched
    request_upload(client, auth, name="fresh.pdf")
    assert client.get("/files", headers=auth).json()["total"] == 2

    # Make the first one two hours old
    with SessionLocal() as db:
        row = db.get(File, __import__("uuid").UUID(file_id))
        row.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
        db.commit()

    request_upload(client, auth, name="another.pdf")

    names = {f["filename"] for f in client.get("/files", headers=auth).json()["files"]}
    assert names == {"fresh.pdf", "another.pdf"}
    assert storage.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0


def test_delete_account_removes_user_and_all_files(client, auth, storage):
    upload(client, auth, storage)
    upload(client, auth, storage, body=b"second")
    assert storage.list_objects_v2(Bucket=BUCKET)["KeyCount"] == 2

    assert client.delete("/auth/me", headers=auth).status_code == 204
    assert storage.list_objects_v2(Bucket=BUCKET).get("KeyCount", 0) == 0
    assert client.get("/auth/me", headers=auth).status_code == 401
    # the email can be used again
    signup(client)
