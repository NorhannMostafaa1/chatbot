from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    knowledge_base_id: Optional[UUID]
    original_name: str
    mime_type: Optional[str]
    extension: Optional[str]
    file_size_bytes: Optional[int]
    processing_status: str
    processing_error: Optional[str]
    page_count: Optional[int]
    extracted_text_length: Optional[int]
    created_at: datetime
    processed_at: Optional[datetime]


class FileProcessingSummary(BaseModel):
    processing_status: str
    pages_parsed: int
    chunks_created: int
    chunks_embedded: int
    error: Optional[str] = None
