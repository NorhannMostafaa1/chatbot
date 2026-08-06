from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import SessionDep, TenantAdminUser, TenantScopedUser
from app.models.database_schema import DatabaseColumn, DatabaseSchema, DatabaseTable
from app.schemas.database_schema import (
    DatabaseColumnOut,
    DatabaseSchemaOut,
    DatabaseTableOut,
    SchemaSyncResponse,
)
from app.services.database import connection_service
from app.services.database.schema_discovery import discover_schema

router = APIRouter(prefix="/api/database-connections", tags=["database-schema"])


@router.post("/{connection_id}/sync-schema", response_model=SchemaSyncResponse)
async def sync_schema(db: SessionDep, current_user: TenantAdminUser, connection_id: UUID) -> SchemaSyncResponse:
    connection = connection_service.get_connection_or_404(db, connection_id)
    result = discover_schema(db, connection)
    db.commit()
    return SchemaSyncResponse(
        schema_sync_status=connection.schema_sync_status,
        schemas_discovered=result.schemas_discovered,
        tables_discovered=result.tables_discovered,
        columns_discovered=result.columns_discovered,
        tables_removed=result.tables_removed,
        errors=result.errors,
    )


@router.get("/{connection_id}/schemas", response_model=list[DatabaseSchemaOut])
async def list_schemas(db: SessionDep, current_user: TenantScopedUser, connection_id: UUID) -> list[DatabaseSchemaOut]:
    connection = connection_service.get_connection_or_404(db, connection_id)  # tenant check + 404
    return (
        db.query(DatabaseSchema)
        .filter(DatabaseSchema.connection_id == connection.id)
        .order_by(DatabaseSchema.schema_name)
        .all()
    )


@router.get("/{connection_id}/tables", response_model=list[DatabaseTableOut])
async def list_tables(db: SessionDep, current_user: TenantScopedUser, connection_id: UUID) -> list[DatabaseTableOut]:
    connection = connection_service.get_connection_or_404(db, connection_id)  # tenant check + 404

    tables = (
        db.query(DatabaseTable)
        .filter(DatabaseTable.connection_id == connection.id)
        .order_by(DatabaseTable.table_name)
        .all()
    )
    if not tables:
        return []

    table_ids = [t.id for t in tables]
    columns_by_table: dict = {t.id: [] for t in tables}
    for col in db.query(DatabaseColumn).filter(DatabaseColumn.table_id.in_(table_ids)).order_by(DatabaseColumn.ordinal_position).all():
        columns_by_table.setdefault(col.table_id, []).append(DatabaseColumnOut.model_validate(col))

    output = []
    for t in tables:
        out = DatabaseTableOut.model_validate(t)
        out.columns = columns_by_table.get(t.id, [])
        output.append(out)
    return output
