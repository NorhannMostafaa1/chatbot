from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant_context import apply_tenant_filter
from app.models.file import File


def list_for_tenant(db: Session, knowledge_base_id: UUID | None = None) -> list[File]:
    query = apply_tenant_filter(db.query(File), File)
    if knowledge_base_id is not None:
        query = query.filter(File.knowledge_base_id == knowledge_base_id)
    return query.order_by(File.created_at.desc()).all()


def get_by_id(db: Session, file_id: UUID) -> File | None:
    return apply_tenant_filter(db.query(File), File).filter(File.id == file_id).first()


def save(db: Session, file_row: File) -> File:
    db.add(file_row)
    db.flush()
    db.refresh(file_row)
    return file_row


def delete(db: Session, file_row: File) -> None:
    db.delete(file_row)
    db.flush()
