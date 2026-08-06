from typing import Optional
from uuid import UUID

from fastapi import APIRouter, File as FastAPIFile, Form, UploadFile, status

from app.api.dependencies import SessionDep, TenantScopedUser
from app.exceptions import NotFoundError
from app.repositories import file_repository as repo
from app.schemas.file import FileOut
from app.services.documents import document_processor, upload_service
from app.services.documents.document_processor import DocumentProcessingError
from app.storage.local_storage import get_storage_backend

router = APIRouter(prefix="/api/files", tags=["files"])


def _get_file_or_404(db: SessionDep, file_id: UUID):
    file_row = repo.get_by_id(db, file_id)
    if file_row is None:
        raise NotFoundError("File not found.")
    return file_row


@router.post("/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    db: SessionDep,
    current_user: TenantScopedUser,
    file: UploadFile = FastAPIFile(...),
    knowledge_base_id: Optional[UUID] = Form(default=None),
) -> FileOut:
    file_bytes = await file.read()
    file_row = upload_service.upload_file(
        db, current_user.id, knowledge_base_id, file.filename, file_bytes, file.content_type
    )
    db.commit()
    db.refresh(file_row)

    if knowledge_base_id is not None:
        # Only files attached to a knowledge base get processed
        # immediately — an unattached upload just sits as processing_status
        # 'pending' until attached (there'd be nowhere to index the chunks).
        try:
            document_processor.process_file(db, file_row, file_bytes)
        except DocumentProcessingError:
            pass
        db.commit()
        db.refresh(file_row)

    return file_row


@router.get("", response_model=list[FileOut])
async def list_files(
    db: SessionDep, current_user: TenantScopedUser, knowledge_base_id: Optional[UUID] = None
) -> list[FileOut]:
    return repo.list_for_tenant(db, knowledge_base_id=knowledge_base_id)


@router.get("/{file_id}", response_model=FileOut)
async def get_file(db: SessionDep, current_user: TenantScopedUser, file_id: UUID) -> FileOut:
    return _get_file_or_404(db, file_id)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(db: SessionDep, current_user: TenantScopedUser, file_id: UUID) -> None:
    file_row = _get_file_or_404(db, file_id)
    storage_path = file_row.storage_path
    repo.delete(db, file_row)  # cascades to delete its document_chunks via FK
    db.commit()
    get_storage_backend().delete_file(storage_path)


@router.post("/{file_id}/reprocess", response_model=FileOut)
async def reprocess_file(db: SessionDep, current_user: TenantScopedUser, file_id: UUID) -> FileOut:
    file_row = _get_file_or_404(db, file_id)
    file_bytes = get_storage_backend().read_file(file_row.storage_path)

    try:
        document_processor.process_file(db, file_row, file_bytes)
    except DocumentProcessingError:
        pass
    db.commit()
    db.refresh(file_row)
    return file_row
