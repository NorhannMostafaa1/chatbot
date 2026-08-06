import uuid
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class TablePermission(Base):
    __tablename__ = "table_permissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    role_id = Column(UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"))
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    connection_id = Column(UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    table_id = Column(UUID(as_uuid=True), ForeignKey("database_tables.id", ondelete="CASCADE"), nullable=False)
    can_read = Column(Boolean, nullable=False, default=True)
    can_insert = Column(Boolean, nullable=False, default=False)
    can_update = Column(Boolean, nullable=False, default=False)
    can_delete = Column(Boolean, nullable=False, default=False)
    row_filter = Column(JSONB, nullable=False, default={})
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class ColumnPermission(Base):
    __tablename__ = "column_permissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    table_permission_id = Column(UUID(as_uuid=True), ForeignKey("table_permissions.id", ondelete="CASCADE"), nullable=False)
    column_id = Column(UUID(as_uuid=True), ForeignKey("database_columns.id", ondelete="CASCADE"), nullable=False)
    can_read = Column(Boolean, nullable=False, default=True)
    can_filter = Column(Boolean, nullable=False, default=True)
    can_aggregate = Column(Boolean, nullable=False, default=True)
    mask_type = Column(String(50))
