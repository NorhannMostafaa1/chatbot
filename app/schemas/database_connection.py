from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import SUPPORTED_DATABASE_TYPES


class DatabaseConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    database_type: str
    host: Optional[str] = None
    port: Optional[int] = None
    database_name: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None  # write-only; encrypted before storage, never returned
    connection_string: Optional[str] = None  # write-only alternative to discrete fields
    ssl_enabled: bool = False
    ssl_settings: dict[str, Any] = {}
    connection_options: dict[str, Any] = {}

    @field_validator("database_type")
    @classmethod
    def _validate_database_type(cls, v: str) -> str:
        if v not in SUPPORTED_DATABASE_TYPES:
            raise ValueError(f"database_type must be one of {sorted(SUPPORTED_DATABASE_TYPES)}")
        return v


class DatabaseConnectionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    host: Optional[str] = None
    port: Optional[int] = None
    database_name: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None  # only re-encrypted if provided
    connection_string: Optional[str] = None
    ssl_enabled: Optional[bool] = None
    ssl_settings: Optional[dict[str, Any]] = None
    connection_options: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None


class DatabaseConnectionOut(BaseModel):
    """Response shape. Deliberately excludes encrypted_password /
    encrypted_connection_string — credentials never round-trip to the client."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    database_type: str
    host: Optional[str]
    port: Optional[int]
    database_name: Optional[str]
    username: Optional[str]
    ssl_enabled: bool
    connection_options: dict[str, Any]
    status: str
    last_tested_at: Optional[datetime]
    last_test_message: Optional[str]
    schema_sync_status: Optional[str]
    last_schema_sync_at: Optional[datetime]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ConnectionTestResponse(BaseModel):
    success: bool
    message: str
    latency_ms: Optional[int] = None
