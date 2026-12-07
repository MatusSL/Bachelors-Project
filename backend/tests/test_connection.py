import pytest

from backend.database.connection import to_sqlalchemy_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgres://u:p@host:5432/db", "postgresql+psycopg"),
        ("postgresql+psycopg://u:p@host:5432/db", "postgresql+psycopg"),
        ("sqlite:///local.db", "sqlite"),
    ],
)
def test_to_sqlalchemy_url_uses_psycopg_for_plain_postgres_urls(raw, expected):
    assert to_sqlalchemy_url(raw).drivername == expected
