from pydantic import BaseModel, ConfigDict
from typing import Optional, Dict, Any
from uuid import UUID
from datetime import datetime

class TenantBase(BaseModel):
    name: str
    code: str
    status: str = "active"
    settings: Dict[str, Any] = {}

class TenantCreate(TenantBase):
    pass

class TenantInDBBase(TenantBase):
    id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class Tenant(TenantInDBBase):
    pass
