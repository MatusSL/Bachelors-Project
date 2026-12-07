from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from backend.core import auth as auth_core
from backend.core import session_repository
from backend.core import user_repository
from backend.routes import auth as auth_routes
from backend.schemas.db import RefreshTokenRecord, utc_now

SETTINGS = SimpleNamespace(
    jwt_secret="s" * 32,
    access_token_minutes=15,
    refresh_token_days=7,
    cookie_secure=False,
)
CREDENTIALS = {"email": "Ada@Example.com", "password": "correct horse battery"}


@pytest.fixture
def engine(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def get_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    monkeypatch.setattr(session_repository, "get_db", get_db)
    monkeypatch.setattr(auth_core, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(auth_routes, "get_settings", lambda: SETTINGS)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.include_router(auth_routes.router, prefix="/api")
    return TestClient(app)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_returns_token_user_and_refresh_cookie(client):
    response = client.post("/api/auth/register", json=CREDENTIALS)

    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["token_type"] == "bearer"
    assert "refresh_token" in response.cookies
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "path=/api/auth" in set_cookie
    assert "samesite=lax" in set_cookie


def test_register_rejects_duplicate_email_case_insensitively(client):
    client.post("/api/auth/register", json=CREDENTIALS)

    response = client.post("/api/auth/register", json={**CREDENTIALS, "email": "ADA@example.com"})

    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": "long enough password"},
        {"email": "ada@example.com", "password": "short"},
    ],
)
def test_register_validates_input(client, payload):
    assert client.post("/api/auth/register", json=payload).status_code == 422


def test_login_and_me(client):
    client.post("/api/auth/register", json=CREDENTIALS)

    login = client.post("/api/auth/login", json=CREDENTIALS)
    me = client.get("/api/auth/me", headers=bearer(login.json()["access_token"]))

    assert login.status_code == 200
    assert me.json()["email"] == "ada@example.com"


@pytest.mark.parametrize(
    "payload",
    [
        {**CREDENTIALS, "password": "wrong password!"},
        {"email": "nobody@example.com", "password": "whatever password"},
    ],
    ids=["wrong-password", "unknown-email"],
)
def test_login_failures_share_one_generic_error(client, payload):
    client.post("/api/auth/register", json=CREDENTIALS)

    response = client.post("/api/auth/login", json=payload)

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_refresh_rotates_the_cookie_and_issues_a_new_access_token(client):
    client.post("/api/auth/register", json=CREDENTIALS)
    first_cookie = client.cookies["refresh_token"]

    response = client.post("/api/auth/refresh")

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "ada@example.com"
    assert client.cookies["refresh_token"] != first_cookie


def test_reusing_a_rotated_refresh_token_revokes_the_whole_family(client, engine):
    client.post("/api/auth/register", json=CREDENTIALS)
    stolen = client.cookies["refresh_token"]
    client.post("/api/auth/refresh")
    current = client.cookies["refresh_token"]

    client.cookies.set("refresh_token", stolen, path="/api/auth")
    reuse = client.post("/api/auth/refresh")

    client.cookies.set("refresh_token", current, path="/api/auth")
    after = client.post("/api/auth/refresh")

    assert reuse.status_code == 401
    assert after.status_code == 401
    with Session(engine) as db:
        assert all(t.revoked_at is not None for t in db.exec(select(RefreshTokenRecord)).all())


def test_expired_refresh_token_is_rejected(client, engine):
    client.post("/api/auth/register", json=CREDENTIALS)
    with Session(engine) as db:
        record = db.exec(select(RefreshTokenRecord)).one()
        record.expires_at = utc_now() - timedelta(seconds=1)
        db.add(record)
        db.commit()

    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_without_cookie_is_rejected(client):
    assert client.post("/api/auth/refresh").status_code == 401


def test_logout_revokes_the_refresh_token(client):
    client.post("/api/auth/register", json=CREDENTIALS)
    token = client.cookies["refresh_token"]

    logout = client.post("/api/auth/logout")
    client.cookies.set("refresh_token", token, path="/api/auth")

    assert logout.status_code == 204
    assert client.post("/api/auth/refresh").status_code == 401


def test_me_requires_a_valid_access_token(client):
    assert client.get("/api/auth/me", headers=bearer("garbage")).status_code == 401


def test_user_repository_returns_none_for_malformed_user_id(engine):
    assert user_repository.get_user("not-a-uuid") is None
