import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routes import auth as auth_routes
from backend.routes import sessions as session_routes

CREDENTIALS = {"email": "ada@example.com", "password": "correct horse battery"}


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(auth_routes.router, prefix="/api")
    app.include_router(session_routes.router, prefix="/api")
    return TestClient(app)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_refresh_and_reuse_detection(client):
    assert client.post("/api/auth/register", json=CREDENTIALS).status_code == 201
    assert client.post("/api/auth/register", json=CREDENTIALS).status_code == 409

    login = client.post("/api/auth/login", json=CREDENTIALS)
    stolen = client.cookies["refresh_token"]
    rotated = client.post("/api/auth/refresh")
    current = client.cookies["refresh_token"]

    client.cookies.set("refresh_token", stolen, path="/api/auth")
    reuse = client.post("/api/auth/refresh")
    client.cookies.set("refresh_token", current, path="/api/auth")
    after_reuse = client.post("/api/auth/refresh")

    assert login.status_code == 200
    assert rotated.status_code == 200
    assert reuse.status_code == 401
    assert after_reuse.status_code == 401


def test_users_only_see_their_own_sessions(client):
    ada = client.post("/api/auth/register", json=CREDENTIALS).json()["access_token"]
    bob = client.post("/api/auth/register", json={**CREDENTIALS, "email": "bob@example.com"}).json()["access_token"]

    session_id = client.post("/api/sessions", headers=bearer(ada)).json()["session"]["id"]

    assert client.get(f"/api/sessions/{session_id}", headers=bearer(ada)).status_code == 200
    assert client.get(f"/api/sessions/{session_id}", headers=bearer(bob)).status_code == 404
    assert client.get("/api/sessions", headers=bearer(bob)).json() == []
