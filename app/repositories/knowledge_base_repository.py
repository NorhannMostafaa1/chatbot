from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant_context import apply_tenant_filter
from app.models.knowledge_base import KnowledgeBase


def list_for_tenant(db: Session) -> list[KnowledgeBase]:
    return apply_tenant_filter(db.query(KnowledgeBase), KnowledgeBase).order_by(
        KnowledgeBase.created_at.desc()
    ).all()


def get_by_id(db: Session, kb_id: UUID) -> KnowledgeBase | None:
    return apply_tenant_filter(db.query(KnowledgeBase), KnowledgeBase).filter(KnowledgeBase.id == kb_id).first()


def get_by_name(db: Session, name: str) -> KnowledgeBase | None:
    return apply_tenant_filter(db.query(KnowledgeBase), KnowledgeBase).filter(KnowledgeBase.name == name).first()


def save(db: Session, kb: KnowledgeBase) -> KnowledgeBase:
    db.add(kb)
    db.flush()
    db.refresh(kb)
    return kb
