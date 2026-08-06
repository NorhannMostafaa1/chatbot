from uuid import UUID

from fastapi import APIRouter, status

from app.api.dependencies import SessionDep, TenantAdminUser, TenantScopedUser
from app.schemas.database_connection import (
    ConnectionTestResponse,
    DatabaseConnectionCreate,
    DatabaseConnectionOut,
    DatabaseConnectionUpdate,
)
from app.services.database import connection_service

router = APIRouter(prefix="/api/database-connections", tags=["database-connections"])


@router.post("", response_model=DatabaseConnectionOut, status_code=status.HTTP_201_CREATED)
async def create_database_connection(
    db: SessionDep, current_user: TenantAdminUser, payload: DatabaseConnectionCreate
) -> DatabaseConnectionOut:
    connection = connection_service.create_connection(db, current_user.id, payload)
    db.commit()
    db.refresh(connection)
    return connection


@router.get("", response_model=list[DatabaseConnectionOut])
async def list_database_connections(db: SessionDep, current_user: TenantScopedUser) -> list[DatabaseConnectionOut]:
    return connection_service.list_connections(db)


@router.get("/{connection_id}", response_model=DatabaseConnectionOut)
async def get_database_connection(
    db: SessionDep, current_user: TenantScopedUser, connection_id: UUID
) -> DatabaseConnectionOut:
    return connection_service.get_connection_or_404(db, connection_id)


@router.put("/{connection_id}", response_model=DatabaseConnectionOut)
async def update_database_connection(
    db: SessionDep, current_user: TenantAdminUser, connection_id: UUID, payload: DatabaseConnectionUpdate
) -> DatabaseConnectionOut:
    connection = connection_service.update_connection(db, connection_id, payload)
    db.commit()
    db.refresh(connection)
    return connection


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_database_connection(db: SessionDep, current_user: TenantAdminUser, connection_id: UUID) -> None:
    connection_service.delete_connection(db, connection_id)
    db.commit()


@router.post("/{connection_id}/test", response_model=ConnectionTestResponse)
async def test_database_connection(
    db: SessionDep, current_user: TenantAdminUser, connection_id: UUID
) -> ConnectionTestResponse:
    result = connection_service.test_existing_connection(db, connection_id)
    db.commit()
    return ConnectionTestResponse(success=result.success, message=result.message, latency_ms=result.latency_ms)
