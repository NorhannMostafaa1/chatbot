import uuid
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, Text, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class DatabaseConnection(Base):
    __tablename__ = "database_connections"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_database_connection_name"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    name = Column(String(200), nullable=False)
    database_type = Column(String(50), nullable=False) # postgresql, sqlserver, mysql, oracle
    host = Column(String(255))
    port = Column(Integer)
    database_name = Column(String(255))
    username = Column(String(255))
    encrypted_password = Column(Text)
    encrypted_connection_string = Column(Text)
    ssl_enabled = Column(Boolean, nullable=False, default=False)
    ssl_settings = Column(JSONB, nullable=False, default={})
    connection_options = Column(JSONB, nullable=False, default={})
    status = Column(String(30), nullable=False, default='pending')
    last_tested_at = Column(DateTime(timezone=True))
    last_test_message = Column(Text)
    schema_sync_status = Column(String(30), default='pending')
    last_schema_sync_at = Column(DateTime(timezone=True))
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
