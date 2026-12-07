from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import URL, Engine, make_url
from sqlmodel import Session, create_engine

from backend.config import get_settings

PSYCOPG_DRIVER = "postgresql+psycopg"


def to_sqlalchemy_url(raw_url: str) -> URL:
    url = make_url(raw_url)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername=PSYCOPG_DRIVER)
    return url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = to_sqlalchemy_url(get_settings().database_url)
    connect_args = {"prepare_threshold": None} if url.drivername == PSYCOPG_DRIVER else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


@contextmanager
def get_db() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
