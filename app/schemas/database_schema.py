from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatabaseSchemaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    connection_id: UUID
    schema_name: str
    description: Optional[str]
    created_at: datetime
    updated_at: datetime


class DatabaseColumnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    column_name: str
    data_type: str
    ordinal_position: Optional[int]
    is_nullable: Optional[bool]
    is_primary_key: bool
    is_foreign_key: bool
    is_sensitive: bool
    referenced_schema: Optional[str]
    referenced_table: Optional[str]
    referenced_column: Optional[str]
    description: Optional[str]


class DatabaseTableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    schema_id: Optional[UUID]
    table_name: str
    table_type: str
    description: Optional[str]
    estimated_row_count: Optional[int]
    primary_key_columns: list[str]
    is_enabled: bool
    is_sensitive: bool
    created_at: datetime
    updated_at: datetime
    columns: list[DatabaseColumnOut] = []


class SchemaSyncResponse(BaseModel):
    schema_sync_status: str
    schemas_discovered: int
    tables_discovered: int
    columns_discovered: int
    tables_removed: int
    errors: list[str] = []
