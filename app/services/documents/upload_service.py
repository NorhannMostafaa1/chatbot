from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant_context import require_current_tenant_id
from app.exceptions import AppError
from app.models.file import File
from app.repositories import file_repository as repo
from app.storage.local_storage import get_storage_backend


class UnsupportedFileTypeError(AppError):
    status_code = 400
    error_code = "unsupported_file_type"


class FileTooLargeError(AppError):
    status_code = 400
    error_code = "file_too_large"


def upload_file(
    db: Session,
    uploaded_by: UUID,
    knowledge_base_id: UUID | None,
    original_name: str,
    file_bytes: bytes,
    mime_type: str | None,
) -> File:
    tenant_id = require_current_tenant_id()

    extension = "." + original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    if extension not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"'{extension}' is not a supported file type. Allowed: {', '.join(settings.ALLOWED_UPLOAD_EXTENSIONS)}."
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise FileTooLargeError(f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB}MB upload limit.")

    backend = get_storage_backend()
    stored_name, storage_path, checksum = backend.save_file(tenant_id, original_name, file_bytes)

    file_row = File(
        tenant_id=tenant_id,
        knowledge_base_id=knowledge_base_id,
        uploaded_by=uploaded_by,
        original_name=original_name,
        stored_name=stored_name,
        storage_path=storage_path,
        mime_type=mime_type,
        extension=extension,
        file_size_bytes=len(file_bytes),
        checksum=checksum,
        processing_status="pending",
    )
    return repo.save(db, file_row)
