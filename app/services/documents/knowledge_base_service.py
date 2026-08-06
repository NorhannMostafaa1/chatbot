from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant_context import require_current_tenant_id
from app.exceptions import AppError, NotFoundError
from app.models.knowledge_base import KnowledgeBase
from app.repositories import knowledge_base_repository as repo
from app.schemas.knowledge_base import KnowledgeBaseCreate


class DuplicateKnowledgeBaseNameError(AppError):
    status_code = 409
    error_code = "duplicate_knowledge_base_name"


def create_knowledge_base(db: Session, created_by: UUID, payload: KnowledgeBaseCreate) -> KnowledgeBase:
    tenant_id = require_current_tenant_id()
    if repo.get_by_name(db, payload.name) is not None:
        raise DuplicateKnowledgeBaseNameError(f"A knowledge base named '{payload.name}' already exists for this tenant.")

    kb = KnowledgeBase(
        tenant_id=tenant_id,
        created_by=created_by,
        name=payload.name,
        description=payload.description,
        chunking_config=payload.chunking_config,
    )
    return repo.save(db, kb)


def list_knowledge_bases(db: Session) -> list[KnowledgeBase]:
    return repo.list_for_tenant(db)


def get_knowledge_base_or_404(db: Session, kb_id: UUID) -> KnowledgeBase:
    kb = repo.get_by_id(db, kb_id)
    if kb is None:
        raise NotFoundError("Knowledge base not found.")
    return kb
