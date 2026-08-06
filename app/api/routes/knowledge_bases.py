from uuid import UUID

from fastapi import APIRouter, File as FastAPIFile, UploadFile, status

from app.api.dependencies import SessionDep, TenantScopedUser
from app.schemas.file import FileOut
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseOut
from app.services.documents import document_processor, knowledge_base_service, upload_service
from app.services.documents.document_processor import DocumentProcessingError

router = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge-bases"])


@router.post("", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
async def create_knowledge_base(
    db: SessionDep, current_user: TenantScopedUser, payload: KnowledgeBaseCreate
) -> KnowledgeBaseOut:
    kb = knowledge_base_service.create_knowledge_base(db, current_user.id, payload)
    db.commit()
    db.refresh(kb)
    return kb


@router.get("", response_model=list[KnowledgeBaseOut])
async def list_knowledge_bases(db: SessionDep, current_user: TenantScopedUser) -> list[KnowledgeBaseOut]:
    return knowledge_base_service.list_knowledge_bases(db)


@router.post("/{kb_id}/files", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload_file_to_knowledge_base(
    db: SessionDep,
    current_user: TenantScopedUser,
    kb_id: UUID,
    file: UploadFile = FastAPIFile(...),
) -> FileOut:
    knowledge_base_service.get_knowledge_base_or_404(db, kb_id)  # tenant check + 404

    file_bytes = await file.read()
    file_row = upload_service.upload_file(
        db, current_user.id, kb_id, file.filename, file_bytes, file.content_type
    )
    db.commit()
    db.refresh(file_row)

    # Synchronous processing today (no Celery worker exists yet — see
    # document_processor.py's module docstring). The upload itself already
    # succeeded at this point, so a processing failure is reflected as
    # processing_status='failed' on the returned file, not an HTTP error —
    # same pattern as a database connection that saves successfully but
    # fails its live connectivity test in step 3.
    try:
        document_processor.process_file(db, file_row, file_bytes)
    except DocumentProcessingError:
        pass  # file_row.processing_status/.processing_error already set by process_file
    db.commit()
    db.refresh(file_row)
    return file_row
