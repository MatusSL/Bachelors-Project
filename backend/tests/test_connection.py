import pytest

from backend.database import connection


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgres://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgresql+psycopg://u:p@host:5432/db", "postgresql+psycopg"),
        ("sqlite:///local.db", "sqlite"),
    ],
)
def test_get_database_url_uses_psycopg_for_plain_postgres_urls(monkeypatch, raw, expected):
    monkeypatch.setenv("DATABASE_URL", raw)

    assert connection.get_database_url().drivername == expected


def test_get_database_url_requires_env_var(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValueError):
        connection.get_database_url()
