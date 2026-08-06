import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.security import get_password_hash
from app.models import User


@pytest.fixture()
def client(db, monkeypatch):
    """
    Override the app's get_db dependency to reuse the test's transactional
    session, so data seeded in the test is visible to the request and gets
    rolled back afterward like every other test.
    """
    from app.api.dependencies import get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def active_user(db, tenant):
    user = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        email="login-test@acme.com",
        password_hash=get_password_hash("correct-horse-battery-staple"),
        status="active",
    )
    db.add(user)
    db.flush()
    return user


def test_login_with_correct_credentials_returns_token_pair(client, active_user):
    resp = client.post(
        "/api/auth/login",
        data={"username": active_user.email, "password": "correct-horse-battery-staple"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body and "refresh_token" in body
    assert body["token_type"] == "bearer"


def test_login_with_wrong_password_is_rejected(client, active_user):
    resp = client.post(
        "/api/auth/login",
        data={"username": active_user.email, "password": "wrong-password"},
    )
    assert resp.status_code == 400


def test_inactive_user_cannot_login(client, db, tenant):
    user = User(
        id=uuid.uuid4(), tenant_id=tenant.id, email="inactive@acme.com",
        password_hash=get_password_hash("whatever"), status="disabled",
    )
    db.add(user)
    db.flush()

    resp = client.post("/api/auth/login", data={"username": user.email, "password": "whatever"})
    assert resp.status_code == 400


def test_me_requires_a_valid_token(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_user_with_valid_token(client, active_user):
    login = client.post(
        "/api/auth/login",
        data={"username": active_user.email, "password": "correct-horse-battery-staple"},
    )
    token = login.json()["access_token"]

    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == active_user.email


def test_refresh_token_issues_a_new_access_token(client, active_user):
    login = client.post(
        "/api/auth/login",
        data={"username": active_user.email, "password": "correct-horse-battery-staple"},
    )
    refresh_token = login.json()["refresh_token"]

    resp = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 200
    assert "access_token" in resp.json()


def test_access_token_cannot_be_used_as_a_refresh_token(client, active_user):
    login = client.post(
        "/api/auth/login",
        data={"username": active_user.email, "password": "correct-horse-battery-staple"},
    )
    access_token = login.json()["access_token"]

    resp = client.post("/api/auth/refresh", json={"refresh_token": access_token})
    assert resp.status_code == 401
