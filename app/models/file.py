import uuid
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, BigInteger, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.database import Base

class File(Base):
    __tablename__ = "files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    knowledge_base_id = Column(UUID(as_uuid=True), ForeignKey("knowledge_bases.id", ondelete="SET NULL"))
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    original_name = Column(String(500), nullable=False)
    stored_name = Column(String(500), nullable=False)
    storage_path = Column(Text, nullable=False)
    mime_type = Column(String(255))
    extension = Column(String(30))
    file_size_bytes = Column(BigInteger)
    checksum = Column(String(128))
    processing_status = Column(String(30), nullable=False, default='pending')
    processing_error = Column(Text)
    page_count = Column(Integer)
    extracted_text_length = Column(BigInteger)
    metadata_json = Column("metadata", JSONB, nullable=False, default={})
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    processed_at = Column(DateTime(timezone=True))
