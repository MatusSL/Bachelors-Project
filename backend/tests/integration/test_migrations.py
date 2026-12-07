from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlmodel import SQLModel

import backend.schemas.db  # noqa: F401

from .conftest import alembic_config


def test_migrations_create_every_table(engine):
    tables = set(inspect(engine).get_table_names())

    assert {"users", "refresh_tokens", "sessions", "messages", "alembic_version"} <= tables


def test_models_match_the_migrated_schema(engine):
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), SQLModel.metadata)

    assert diff == []


def test_migrations_downgrade_and_upgrade_cleanly(engine):
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    assert "messages" in inspect(engine).get_table_names()
