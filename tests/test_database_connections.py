import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.models import DatabaseConnection, Tenant, User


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


# Real, local Postgres this sandbox has installed — used to prove the
# connection test actually connects rather than just parsing a URL.
_REAL_DB_PAYLOAD = {
    "name": "local-test-db",
    "database_type": "postgresql",
    "host": "localhost",
    "port": 5432,
    "database_name": os.environ.get("DATABASE_URL", "").rsplit("/", 1)[-1] or "grader_test2",
    "username": "postgres",
    "password": "postgres",
}


def test_admin_can_create_and_it_is_live_tested(client, admin_user):
    resp = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "active"  # the real connection test succeeded
    assert body["last_test_message"] == "Connection successful."
    assert "password" not in body
    assert "encrypted_password" not in body


def test_bad_credentials_mark_connection_failed_not_500(client, admin_user):
    bad_payload = {**_REAL_DB_PAYLOAD, "name": "bad-creds-db", "password": "definitely-wrong-password"}
    resp = client.post("/api/database-connections", json=bad_payload, headers=_auth_headers(admin_user))
    assert resp.status_code == 201  # connection row is still created...
    body = resp.json()
    assert body["status"] == "failed"  # ...but marked failed, not silently "active"
    assert "definitely-wrong-password" not in body["last_test_message"]  # never leak the secret


def test_password_is_encrypted_at_rest(client, admin_user, db):
    resp = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    connection_id = resp.json()["id"]

    row = db.query(DatabaseConnection).filter(DatabaseConnection.id == uuid.UUID(connection_id)).first()
    assert row.encrypted_password is not None
    assert row.encrypted_password != "postgres"
    assert "postgres" not in row.encrypted_password or len(row.encrypted_password) > 50  # not stored in plaintext


def test_regular_user_cannot_create_connection(client, regular_user):
    resp = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(regular_user))
    assert resp.status_code == 403


def test_regular_user_can_list_and_read(client, admin_user, regular_user):
    client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    resp = client.get("/api/database-connections", headers=_auth_headers(regular_user))
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_connection_from_other_tenant_is_invisible(client, admin_user, db):
    create = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    connection_id = create.json()["id"]

    other_tenant = Tenant(id=uuid.uuid4(), name="Other Co", code=f"other-{uuid.uuid4().hex[:8]}")
    db.add(other_tenant)
    db.flush()
    other_admin = User(
        id=uuid.uuid4(), tenant_id=other_tenant.id, email="admin@other.com",
        password_hash=get_password_hash("whatever123"), status="active", is_tenant_admin=True,
    )
    db.add(other_admin)
    db.flush()

    resp = client.get(f"/api/database-connections/{connection_id}", headers=_auth_headers(other_admin))
    assert resp.status_code == 404  # not 403 — the other tenant shouldn't even learn it exists

    resp = client.get("/api/database-connections", headers=_auth_headers(other_admin))
    assert resp.json() == []


def test_duplicate_name_within_tenant_is_rejected(client, admin_user):
    client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    resp = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    assert resp.status_code == 409


def test_update_password_retests_connection(client, admin_user):
    create = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    connection_id = create.json()["id"]
    assert create.json()["status"] == "active"

    resp = client.put(
        f"/api/database-connections/{connection_id}",
        json={"password": "wrong-now"},
        headers=_auth_headers(admin_user),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"


def test_explicit_test_endpoint(client, admin_user):
    create = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    connection_id = create.json()["id"]

    resp = client.post(f"/api/database-connections/{connection_id}/test", headers=_auth_headers(admin_user))
    assert resp.status_code == 200
    assert resp.json()["success"] is True
    assert resp.json()["latency_ms"] is not None


def test_delete_connection(client, admin_user):
    create = client.post("/api/database-connections", json=_REAL_DB_PAYLOAD, headers=_auth_headers(admin_user))
    connection_id = create.json()["id"]

    resp = client.delete(f"/api/database-connections/{connection_id}", headers=_auth_headers(admin_user))
    assert resp.status_code == 204

    resp = client.get(f"/api/database-connections/{connection_id}", headers=_auth_headers(admin_user))
    assert resp.status_code == 404


def test_unsupported_database_type_is_rejected(client, admin_user):
    payload = {**_REAL_DB_PAYLOAD, "name": "bad-type", "database_type": "mongodb"}
    resp = client.post("/api/database-connections", json=payload, headers=_auth_headers(admin_user))
    assert resp.status_code == 422  # pydantic validation error, rejected before it ever reaches the service
