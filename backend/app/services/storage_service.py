import hashlib
import mimetypes
from pathlib import Path
import re
import uuid
from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MomDocument

settings = get_settings()

ALLOWED_MIME_BY_EXT = {
    ".pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "application/zip",
    },
}


def sanitize_filename(filename: str) -> str:
    name = Path(filename).name
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip()
    return name or "uploaded_document"


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def validate_magic_bytes(ext: str, content: bytes) -> None:
    if len(content) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty or corrupted.",
        )
    if ext == ".pdf" and not content[:5].startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file header. Please upload a valid PDF document.",
        )
    if ext == ".docx" and not content[:4].startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid DOCX file archive. Please upload a valid Word (.docx) document.",
        )


async def validate_and_store_upload(
    file: UploadFile,
    db: Session,
) -> dict:
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No filename provided.",
        )

    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in settings.allowed_extension_set:
        allowed = ", ".join(sorted(settings.allowed_extension_set))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext or 'unknown'}'. Allowed formats: {allowed}.",
        )

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {settings.max_upload_mb} MB.",
        )

    validate_magic_bytes(ext, content)

    file_hash = compute_sha256(content)
    existing = db.query(MomDocument).filter(MomDocument.file_hash == file_hash).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate upload detected. This exact file was already uploaded as "
                f"'{existing.original_filename}' (Document ID #{existing.id})."
            ),
        )

    stored_filename = f"{uuid.uuid4().hex}{ext}"
    dest = settings.upload_path / stored_filename
    dest.write_bytes(content)

    guessed_mime = file.content_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    if guessed_mime not in ALLOWED_MIME_BY_EXT.get(ext, {guessed_mime}):
        guessed_mime = (
            "application/pdf"
            if ext == ".pdf"
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

    return {
        "original_filename": safe_name,
        "stored_filename": stored_filename,
        "file_path": str(dest),
        "file_ext": ext,
        "mime_type": guessed_mime,
        "file_size_bytes": len(content),
        "file_hash": file_hash,
    }
