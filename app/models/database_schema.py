import uuid
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, Text, Integer, BigInteger, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class DatabaseSchema(Base):
    __tablename__ = "database_schemas"
    __table_args__ = (UniqueConstraint("connection_id", "schema_name", name="uq_database_schema"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    connection_id = Column(UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    schema_name = Column(String(255), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

class DatabaseTable(Base):
    __tablename__ = "database_tables"
    __table_args__ = (
        UniqueConstraint("connection_id", "schema_id", "table_name", name="uq_database_table"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    connection_id = Column(UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    schema_id = Column(UUID(as_uuid=True), ForeignKey("database_schemas.id", ondelete="CASCADE"))
    table_name = Column(String(255), nullable=False)
    table_type = Column(String(50), nullable=False, default='table')
    description = Column(Text)
    estimated_row_count = Column(BigInteger)
    primary_key_columns = Column(JSONB, nullable=False, default=[])
    is_enabled = Column(Boolean, nullable=False, default=True)
    is_sensitive = Column(Boolean, nullable=False, default=False)
    metadata_json = Column("metadata", JSONB, nullable=False, default={})
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

class DatabaseColumn(Base):
    __tablename__ = "database_columns"
    __table_args__ = (UniqueConstraint("table_id", "column_name", name="uq_database_column"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    table_id = Column(UUID(as_uuid=True), ForeignKey("database_tables.id", ondelete="CASCADE"), nullable=False)
    column_name = Column(String(255), nullable=False)
    data_type = Column(String(100), nullable=False)
    ordinal_position = Column(Integer)
    is_nullable = Column(Boolean)
    is_primary_key = Column(Boolean, nullable=False, default=False)
    is_foreign_key = Column(Boolean, nullable=False, default=False)
    is_sensitive = Column(Boolean, nullable=False, default=False)
    referenced_schema = Column(String(255))
    referenced_table = Column(String(255))
    referenced_column = Column(String(255))
    description = Column(Text)
    sample_values = Column(JSONB, nullable=False, default=[])
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
