"""
Schema discovery: connects to a customer database_connection and reads its
structure (schemas, tables, columns, primary/foreign keys) into the
application database's metadata cache (database_schemas/tables/columns).

Deliberately uses SQLAlchemy's `inspect()` API rather than hand-written
information_schema/catalog queries per database type. The Inspector
already abstracts over Postgres/MySQL/SQL Server/Oracle catalog
differences, which is exactly the point of the adapter pattern in this
module: one discovery implementation works for every supported database
type, instead of a Postgres-specific query, a MySQL-specific query, etc.

Idempotency: re-running discovery against the same connection UPDATES
existing schema/table/column rows in place (preserving admin-curated
flags like is_enabled/is_sensitive/description) rather than duplicating
them, and DELETES rows for objects that no longer exist at the source
(which cascades to remove any table_permissions/column_permissions that
pointed at them — correct, since permissions for a dropped table are
meaningless). New objects default to is_enabled=True, is_sensitive=False,
so nothing becomes queryable to any user until a table_permission grant
exists for it (see core/permissions.py's default-deny rule) — discovery
alone never grants access to anything.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.core.constants import SQL_BLOCKED_SCHEMAS
from app.core.encryption import decrypt_value
from app.exceptions import AppError
from app.models.database_connection import DatabaseConnection
from app.models.database_schema import DatabaseColumn, DatabaseSchema, DatabaseTable
from app.services.database.dialect_resolver import get_adapter


class SchemaDiscoveryError(AppError):
    status_code = 400
    error_code = "schema_discovery_failed"


@dataclass
class DiscoveryResult:
    schemas_discovered: int = 0
    tables_discovered: int = 0
    columns_discovered: int = 0
    tables_removed: int = 0
    errors: list[str] = field(default_factory=list)


def _is_system_schema(schema_name: str) -> bool:
    return schema_name in SQL_BLOCKED_SCHEMAS or schema_name.startswith("pg_")


def discover_schema(db: Session, connection: DatabaseConnection) -> DiscoveryResult:
    """
    Connect to `connection`'s target database and sync its structure into
    the app database's database_schemas/database_tables/database_columns
    tables, scoped to connection.tenant_id and connection.id.
    """
    result = DiscoveryResult()
    adapter = get_adapter(connection.database_type)
    password = decrypt_value(connection.encrypted_password)
    url = adapter.build_url(connection, password)

    engine = None
    try:
        engine = create_engine(url, connect_args=adapter.default_connect_args())
        with engine.connect() as conn:
            inspector = inspect(conn)
            schema_names = [s for s in inspector.get_schema_names() if not _is_system_schema(s)]

            seen_schema_ids = set()
            for schema_name in schema_names:
                schema_row = _upsert_schema(db, connection, schema_name)
                seen_schema_ids.add(schema_row.id)
                result.schemas_discovered += 1

                table_names = inspector.get_table_names(schema=schema_name)
                seen_table_ids = set()

                for table_name in table_names:
                    try:
                        columns = inspector.get_columns(table_name, schema=schema_name)
                        pk = inspector.get_pk_constraint(table_name, schema=schema_name) or {}
                        fks = inspector.get_foreign_keys(table_name, schema=schema_name) or []
                    except Exception as exc:  # a single unreadable table shouldn't abort the whole sync
                        result.errors.append(f"{schema_name}.{table_name}: {exc}")
                        continue

                    table_row = _upsert_table(db, connection, schema_row, table_name, pk.get("constrained_columns") or [])
                    seen_table_ids.add(table_row.id)
                    result.tables_discovered += 1

                    fk_by_column = {}
                    for fk in fks:
                        for local_col in fk.get("constrained_columns") or []:
                            fk_by_column[local_col] = fk

                    seen_column_names = set()
                    pk_cols = set(pk.get("constrained_columns") or [])
                    for position, col in enumerate(columns):
                        _upsert_column(db, connection, table_row, col, position, pk_cols, fk_by_column)
                        seen_column_names.add(col["name"])
                        result.columns_discovered += 1

                    _remove_stale_columns(db, table_row, seen_column_names)

                result.tables_removed += _remove_stale_tables(db, schema_row, seen_table_ids)

            _remove_stale_schemas(db, connection, seen_schema_ids)

        connection.schema_sync_status = "completed" if not result.errors else "completed_with_errors"
        connection.last_schema_sync_at = datetime.now(timezone.utc)
        db.add(connection)
        db.flush()
        return result

    except Exception as exc:
        connection.schema_sync_status = "failed"
        connection.last_schema_sync_at = datetime.now(timezone.utc)
        db.add(connection)
        db.flush()
        raise SchemaDiscoveryError(f"Schema discovery failed: {exc}") from exc
    finally:
        if engine is not None:
            engine.dispose()


def _upsert_schema(db: Session, connection: DatabaseConnection, schema_name: str) -> DatabaseSchema:
    existing = (
        db.query(DatabaseSchema)
        .filter(DatabaseSchema.connection_id == connection.id, DatabaseSchema.schema_name == schema_name)
        .first()
    )
    if existing:
        return existing
    row = DatabaseSchema(tenant_id=connection.tenant_id, connection_id=connection.id, schema_name=schema_name)
    db.add(row)
    db.flush()
    return row


def _upsert_table(db: Session, connection: DatabaseConnection, schema_row: DatabaseSchema, table_name: str, pk_columns: list[str]) -> DatabaseTable:
    existing = (
        db.query(DatabaseTable)
        .filter(
            DatabaseTable.connection_id == connection.id,
            DatabaseTable.schema_id == schema_row.id,
            DatabaseTable.table_name == table_name,
        )
        .first()
    )
    if existing:
        existing.primary_key_columns = pk_columns
        db.add(existing)
        db.flush()
        return existing
    row = DatabaseTable(
        tenant_id=connection.tenant_id,
        connection_id=connection.id,
        schema_id=schema_row.id,
        table_name=table_name,
        table_type="table",
        primary_key_columns=pk_columns,
        is_enabled=True,
        is_sensitive=False,
    )
    db.add(row)
    db.flush()
    return row


def _upsert_column(db: Session, connection: DatabaseConnection, table_row: DatabaseTable, col: dict, position: int, pk_cols: set, fk_by_column: dict) -> DatabaseColumn:
    col_name = col["name"]
    is_fk = col_name in fk_by_column
    referenced_schema = referenced_table = referenced_column = None
    if is_fk:
        fk = fk_by_column[col_name]
        referenced_schema = fk.get("referred_schema")
        referenced_table = fk.get("referred_table")
        referred_cols = fk.get("referred_columns") or []
        referenced_column = referred_cols[0] if referred_cols else None

    existing = (
        db.query(DatabaseColumn)
        .filter(DatabaseColumn.table_id == table_row.id, DatabaseColumn.column_name == col_name)
        .first()
    )
    data_type = str(col.get("type"))
    is_nullable = bool(col.get("nullable", True))
    is_pk = col_name in pk_cols

    if existing:
        existing.data_type = data_type
        existing.ordinal_position = position
        existing.is_nullable = is_nullable
        existing.is_primary_key = is_pk
        existing.is_foreign_key = is_fk
        existing.referenced_schema = referenced_schema
        existing.referenced_table = referenced_table
        existing.referenced_column = referenced_column
        db.add(existing)
        db.flush()
        return existing

    row = DatabaseColumn(
        tenant_id=connection.tenant_id,
        table_id=table_row.id,
        column_name=col_name,
        data_type=data_type,
        ordinal_position=position,
        is_nullable=is_nullable,
        is_primary_key=is_pk,
        is_foreign_key=is_fk,
        is_sensitive=False,
        referenced_schema=referenced_schema,
        referenced_table=referenced_table,
        referenced_column=referenced_column,
        sample_values=[],
    )
    db.add(row)
    db.flush()
    return row


def _remove_stale_columns(db: Session, table_row: DatabaseTable, seen_column_names: set) -> int:
    stale = (
        db.query(DatabaseColumn)
        .filter(DatabaseColumn.table_id == table_row.id, ~DatabaseColumn.column_name.in_(seen_column_names or [""]))
        .all()
    )
    for row in stale:
        db.delete(row)
    if stale:
        db.flush()
    return len(stale)


def _remove_stale_tables(db: Session, schema_row: DatabaseSchema, seen_table_ids: set) -> int:
    stale = (
        db.query(DatabaseTable)
        .filter(DatabaseTable.schema_id == schema_row.id, ~DatabaseTable.id.in_(seen_table_ids or [None]))
        .all()
    )
    for row in stale:
        db.delete(row)
    if stale:
        db.flush()
    return len(stale)


def _remove_stale_schemas(db: Session, connection: DatabaseConnection, seen_schema_ids: set) -> int:
    stale = (
        db.query(DatabaseSchema)
        .filter(DatabaseSchema.connection_id == connection.id, ~DatabaseSchema.id.in_(seen_schema_ids or [None]))
        .all()
    )
    for row in stale:
        db.delete(row)
    if stale:
        db.flush()
    return len(stale)
