from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlmodel import Session

from backend.core import auth as auth_core
from backend.core import session_repository
from backend.database.connection import to_sqlalchemy_url
from backend.routes import auth as auth_routes

BACKEND_DIR = Path(__file__).resolve().parents[2]

SETTINGS = SimpleNamespace(
    jwt_secret="integration-secret-" + "x" * 32,
    access_token_minutes=15,
    refresh_token_days=7,
    cookie_secure=False,
)


def pytest_collection_modifyitems(items):
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url():
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        yield url
        return

    try:
        from testcontainers.community.postgres import PostgresContainer

        container = PostgresContainer("postgres:17-alpine", driver="psycopg")
        container.start()
    except Exception as e:
        pytest.skip(f"No TEST_DATABASE_URL and Docker is unavailable: {e}")

    try:
        yield container.get_connection_url()
    finally:
        container.stop()


def alembic_config(connection) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.attributes["connection"] = connection
    return config


@pytest.fixture(scope="session")
def engine(database_url) -> Engine:
    engine = create_engine(to_sqlalchemy_url(database_url))
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def postgres(engine, monkeypatch):
    @contextmanager
    def get_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    monkeypatch.setattr(session_repository, "get_db", get_db)
    monkeypatch.setattr(auth_core, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(auth_routes, "get_settings", lambda: SETTINGS)
    yield engine
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, refresh_tokens, sessions, messages CASCADE"))
