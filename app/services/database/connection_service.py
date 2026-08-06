from uuid import UUID

from sqlalchemy.orm import Session

from app.core.encryption import decrypt_value, encrypt_value
from app.core.tenant_context import require_current_tenant_id
from app.exceptions import AppError, NotFoundError
from app.models.database_connection import DatabaseConnection
from app.repositories import database_connection_repository as repo
from app.schemas.database_connection import DatabaseConnectionCreate, DatabaseConnectionUpdate
from app.services.database.connection_tester import test_connection as run_connection_test


class DuplicateConnectionNameError(AppError):
    status_code = 409
    error_code = "duplicate_connection_name"


def create_connection(db: Session, created_by, payload: DatabaseConnectionCreate) -> DatabaseConnection:
    tenant_id = require_current_tenant_id()

    if repo.get_by_name(db, payload.name) is not None:
        raise DuplicateConnectionNameError(f"A connection named '{payload.name}' already exists for this tenant.")

    connection = DatabaseConnection(
        tenant_id=tenant_id,
        created_by=created_by,
        name=payload.name,
        database_type=payload.database_type,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
        encrypted_password=encrypt_value(payload.password),
        encrypted_connection_string=encrypt_value(payload.connection_string),
        ssl_enabled=payload.ssl_enabled,
        ssl_settings=payload.ssl_settings,
        connection_options=payload.connection_options,
        status="pending",
    )
    connection = repo.save(db, connection)

    # Validate immediately on creation, per the assignment: "The connection
    # is encrypted, validated, and available for authorized chats."
    _run_and_record_test(db, connection, payload.password)
    return connection


def get_connection_or_404(db: Session, connection_id: UUID) -> DatabaseConnection:
    connection = repo.get_by_id(db, connection_id)
    if connection is None:
        raise NotFoundError("Database connection not found.")
    return connection


def list_connections(db: Session) -> list[DatabaseConnection]:
    return repo.list_for_tenant(db)


def update_connection(db: Session, connection_id: UUID, payload: DatabaseConnectionUpdate) -> DatabaseConnection:
    connection = get_connection_or_404(db, connection_id)

    update_data = payload.model_dump(exclude_unset=True)
    plaintext_password_for_retest = None

    for field in ("host", "port", "database_name", "username", "ssl_enabled", "ssl_settings", "connection_options", "is_active"):
        if field in update_data:
            setattr(connection, field, update_data[field])

    if "name" in update_data:
        existing = repo.get_by_name(db, update_data["name"])
        if existing is not None and existing.id != connection.id:
            raise DuplicateConnectionNameError(f"A connection named '{update_data['name']}' already exists for this tenant.")
        connection.name = update_data["name"]

    if "password" in update_data:
        connection.encrypted_password = encrypt_value(update_data["password"])
        plaintext_password_for_retest = update_data["password"]

    if "connection_string" in update_data:
        connection.encrypted_connection_string = encrypt_value(update_data["connection_string"])

    connection = repo.save(db, connection)

    # If credentials or connection details changed, re-validate.
    credential_or_target_changed = bool(
        {"host", "port", "database_name", "username", "password", "connection_string"} & update_data.keys()
    )
    if credential_or_target_changed:
        password = plaintext_password_for_retest or decrypt_value(connection.encrypted_password)
        _run_and_record_test(db, connection, password)

    return connection


def delete_connection(db: Session, connection_id: UUID) -> None:
    connection = get_connection_or_404(db, connection_id)
    repo.delete(db, connection)


def test_existing_connection(db: Session, connection_id: UUID):
    connection = get_connection_or_404(db, connection_id)
    password = decrypt_value(connection.encrypted_password)
    result = _run_and_record_test(db, connection, password)
    return result


def _run_and_record_test(db: Session, connection: DatabaseConnection, plaintext_password: str | None):
    from datetime import datetime, timezone

    result = run_connection_test(connection, plaintext_password)
    connection.status = "active" if result.success else "failed"
    connection.last_tested_at = datetime.now(timezone.utc)
    connection.last_test_message = result.message
    repo.save(db, connection)
    return result
