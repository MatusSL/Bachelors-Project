import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import URL, Engine, make_url
from sqlmodel import Session, create_engine

load_dotenv()

PSYCOPG_DRIVER = "postgresql+psycopg"


def get_database_url() -> URL:
    raw_url = os.getenv("DATABASE_URL")
    if not raw_url:
        raise ValueError("DATABASE_URL must be set")

    url = make_url(raw_url)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername=PSYCOPG_DRIVER)
    return url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = get_database_url()
    connect_args = {"prepare_threshold": None} if url.drivername == PSYCOPG_DRIVER else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


@contextmanager
def get_db() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
