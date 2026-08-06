import uuid
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class QueryExecution(Base):
    __tablename__ = "query_executions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"))
    message_id = Column(UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"))
    connection_id = Column(UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    generated_sql = Column(Text, nullable=False)
    normalized_sql = Column(Text)
    query_type = Column(String(30))
    validation_status = Column(String(30), nullable=False)
    validation_errors = Column(JSONB, nullable=False, default=[])
    applied_row_filters = Column(JSONB, nullable=False, default={})
    referenced_tables = Column(JSONB, nullable=False, default=[])
    referenced_columns = Column(JSONB, nullable=False, default=[])
    execution_status = Column(String(30))
    execution_time_ms = Column(Integer)
    returned_row_count = Column(Integer)
    result_preview = Column(JSONB)
    error_code = Column(String(100))
    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
