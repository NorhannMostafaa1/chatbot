from uuid import UUID

from sqlalchemy.orm import Session

from app.core.tenant_context import apply_tenant_filter
from app.models.database_connection import DatabaseConnection


def list_for_tenant(db: Session) -> list[DatabaseConnection]:
    return apply_tenant_filter(db.query(DatabaseConnection), DatabaseConnection).order_by(
        DatabaseConnection.created_at.desc()
    ).all()


def get_by_id(db: Session, connection_id: UUID) -> DatabaseConnection | None:
    return apply_tenant_filter(db.query(DatabaseConnection), DatabaseConnection).filter(
        DatabaseConnection.id == connection_id
    ).first()


def get_by_name(db: Session, name: str) -> DatabaseConnection | None:
    return apply_tenant_filter(db.query(DatabaseConnection), DatabaseConnection).filter(
        DatabaseConnection.name == name
    ).first()


def save(db: Session, connection: DatabaseConnection) -> DatabaseConnection:
    db.add(connection)
    db.flush()
    db.refresh(connection)
    return connection


def delete(db: Session, connection: DatabaseConnection) -> None:
    db.delete(connection)
    db.flush()
