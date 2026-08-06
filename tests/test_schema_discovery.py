import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.security import create_access_token, get_password_hash
from app.models import DatabaseColumn, DatabaseSchema, DatabaseTable, User


@pytest.fixture()
def client(db):
    from app.api.dependencies import get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_user(db, tenant):
    user = User(
        id=uuid.uuid4(), tenant_id=tenant.id, email="admin@acme.com",
        password_hash=get_password_hash("adminpass123"), status="active", is_tenant_admin=True,
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture()
def regular_user(db, tenant):
    user = User(
        id=uuid.uuid4(), tenant_id=tenant.id, email="member@acme.com",
        password_hash=get_password_hash("memberpass123"), status="active", is_tenant_admin=False,
    )
    db.add(user)
    db.flush()
    return user


def _auth_headers(user):
    token = create_access_token(subject=user.id)
    return {"Authorization": f"Bearer {token}"}


# A real Postgres database with real tables (customers, orders + FK),
# seeded outside this test suite specifically to prove discovery reads an
# actual live schema rather than just parsing a connection string.
_CUSTOMER_DB_PAYLOAD = {
    "name": "fake-customer-db",
    "database_type": "postgresql",
    "host": "localhost",
    "port": 5432,
    "database_name": "fake_customer_db",
    "username": "postgres",
    "password": "postgres",
}


def _create_connection(client, admin_user):
    resp = client.post("/api/database-connections", json=_CUSTOMER_DB_PAYLOAD, headers=_auth_headers(admin_user))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_sync_discovers_real_tables_and_columns(client, admin_user):
    connection_id = _create_connection(client, admin_user)

    resp = client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["schema_sync_status"] == "completed"
    assert body["schemas_discovered"] >= 1
    assert body["tables_discovered"] == 2  # customers, orders
    assert body["columns_discovered"] == 8  # 4 + 4
    assert body["errors"] == []


def test_discovered_tables_endpoint_reflects_real_structure(client, admin_user):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    resp = client.get(f"/api/database-connections/{connection_id}/tables", headers=_auth_headers(admin_user))
    assert resp.status_code == 200
    tables = {t["table_name"]: t for t in resp.json()}
    assert set(tables.keys()) == {"customers", "orders"}

    customers = tables["customers"]
    col_names = {c["column_name"] for c in customers["columns"]}
    assert col_names == {"id", "name", "country", "ssn"}
    id_col = next(c for c in customers["columns"] if c["column_name"] == "id")
    assert id_col["is_primary_key"] is True

    orders = tables["orders"]
    customer_id_col = next(c for c in orders["columns"] if c["column_name"] == "customer_id")
    assert customer_id_col["is_foreign_key"] is True
    assert customer_id_col["referenced_table"] == "customers"


def test_schemas_endpoint(client, admin_user):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    resp = client.get(f"/api/database-connections/{connection_id}/schemas", headers=_auth_headers(admin_user))
    assert resp.status_code == 200
    schema_names = {s["schema_name"] for s in resp.json()}
    assert "public" in schema_names
    # system schemas must never leak into the app's metadata cache
    assert not any(name.startswith("pg_") or name == "information_schema" for name in schema_names)


def test_resync_is_idempotent_not_duplicating(client, admin_user, db):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    resp = client.get(f"/api/database-connections/{connection_id}/tables", headers=_auth_headers(admin_user))
    tables = resp.json()
    assert len(tables) == 2  # not 4 — re-sync updates in place, doesn't duplicate

    count = db.query(DatabaseTable).filter(DatabaseTable.connection_id == uuid.UUID(connection_id)).count()
    assert count == 2


def test_resync_preserves_admin_curated_flags(client, admin_user, db):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    # Simulate an admin manually flagging a column as sensitive after the first sync.
    ssn_col = db.query(DatabaseColumn).join(DatabaseTable).filter(
        DatabaseTable.connection_id == uuid.UUID(connection_id),
        DatabaseColumn.column_name == "ssn",
    ).first()
    ssn_col.is_sensitive = True
    db.flush()

    # Re-sync must not clobber that curated flag.
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    ssn_col_after = db.query(DatabaseColumn).filter(DatabaseColumn.id == ssn_col.id).first()
    assert ssn_col_after.is_sensitive is True


def test_dropped_table_is_removed_on_resync(client, admin_user, db):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    # Drop/add a table directly on the real customer DB (outside our test
    # transaction, using a fresh autocommit-style connection so the change
    # is actually visible to the next discovery sync).
    from sqlalchemy import create_engine
    temp_engine = create_engine("postgresql+psycopg2://postgres:postgres@localhost:5432/fake_customer_db")
    with temp_engine.connect() as conn:
        conn.execute(text("DROP TABLE IF EXISTS orders_temp_for_test"))
        conn.execute(text("CREATE TABLE orders_temp_for_test (id SERIAL PRIMARY KEY)"))
        conn.commit()
    temp_engine.dispose()

    resp = client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))
    assert resp.json()["tables_discovered"] == 3  # customers, orders, orders_temp_for_test

    temp_engine = create_engine("postgresql+psycopg2://postgres:postgres@localhost:5432/fake_customer_db")
    with temp_engine.connect() as conn:
        conn.execute(text("DROP TABLE orders_temp_for_test"))
        conn.commit()
    temp_engine.dispose()

    resp = client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))
    assert resp.status_code == 200
    assert resp.json()["tables_removed"] == 1

    resp = client.get(f"/api/database-connections/{connection_id}/tables", headers=_auth_headers(admin_user))
    table_names = {t["table_name"] for t in resp.json()}
    assert table_names == {"customers", "orders"}


def test_regular_user_cannot_trigger_sync(client, admin_user, regular_user):
    connection_id = _create_connection(client, admin_user)
    resp = client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(regular_user))
    assert resp.status_code == 403


def test_regular_user_can_read_discovered_schema(client, admin_user, regular_user):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    resp = client.get(f"/api/database-connections/{connection_id}/tables", headers=_auth_headers(regular_user))
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_new_columns_default_to_not_sensitive_and_tables_stay_enabled(client, admin_user, db):
    connection_id = _create_connection(client, admin_user)
    client.post(f"/api/database-connections/{connection_id}/sync-schema", headers=_auth_headers(admin_user))

    table = db.query(DatabaseTable).filter(
        DatabaseTable.connection_id == uuid.UUID(connection_id), DatabaseTable.table_name == "customers"
    ).first()
    assert table.is_enabled is True
    assert table.is_sensitive is False
    for col in db.query(DatabaseColumn).filter(DatabaseColumn.table_id == table.id).all():
        assert col.is_sensitive is False  # discovery never auto-flags sensitivity; that's a human decision
