from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from backend.core import session_repository as repo
from backend.core.session_state import SessionState
from backend.schemas.constants import AppType, ContextMessage
from backend.schemas.db import MessageRecord, SessionRecord
from backend.schemas.exceptions import DatabaseError


USER = str(uuid.uuid4())
OTHER_USER = str(uuid.uuid4())
BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def engine(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    @contextmanager
    def get_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    monkeypatch.setattr(repo, "get_db", get_db)
    yield engine
    engine.dispose()


def insert(engine, *records):
    with Session(engine) as db:
        for record in records:
            db.add(record)
        db.commit()
        for record in records:
            db.refresh(record)
    return records[0] if len(records) == 1 else records


def make_session(user_id: str = USER, **fields) -> SessionRecord:
    return SessionRecord(user_id=uuid.UUID(user_id), **fields)


def test_create_session_persists_row_for_user(engine):
    session = repo.create_session(USER)

    assert session.user_id == USER
    assert session.title == ""
    assert session.completed is False
    with Session(engine) as db:
        stored = db.get(SessionRecord, uuid.UUID(session.id))
    assert stored is not None
    assert str(stored.user_id) == USER


def test_get_session_by_id_returns_session_for_owner(engine):
    record = insert(engine, make_session(title="Atlas", app_type="web", json_schema={"type": "web-application"}))

    session = repo.get_session_by_id(str(record.id), USER)

    assert session.id == str(record.id)
    assert session.title == "Atlas"
    assert session.app_type == AppType.WEB
    assert session.json_schema == {"type": "web-application"}
    assert session.created_at is not None
    assert session.updated_at is not None


def test_get_session_by_id_hides_sessions_owned_by_other_users(engine):
    record = insert(engine, make_session(user_id=OTHER_USER))

    assert repo.get_session_by_id(str(record.id), USER) is None


@pytest.mark.parametrize("bad_id", ["not-a-uuid", "", "0"])
def test_get_session_by_id_returns_none_for_malformed_id(engine, bad_id):
    assert repo.get_session_by_id(bad_id, USER) is None


def test_list_sessions_returns_only_users_sessions_newest_first(engine):
    older = make_session(title="older", updated_at=BASE_TIME)
    newer = make_session(title="newer", updated_at=BASE_TIME + timedelta(hours=1))
    foreign = make_session(user_id=OTHER_USER, title="foreign")
    insert(engine, older, newer, foreign)

    sessions = repo.list_sessions(USER)

    assert [s.title for s in sessions] == ["newer", "older"]


def test_list_sessions_returns_empty_for_malformed_user_id(engine):
    assert repo.list_sessions("not-a-uuid") == []


def test_get_messages_by_session_id_orders_by_created_at(engine):
    session = insert(engine, make_session())
    insert(
        engine,
        MessageRecord(session_id=session.id, role="assistant", content="hi", created_at=BASE_TIME + timedelta(seconds=1)),
        MessageRecord(session_id=session.id, role="user", content="hello", created_at=BASE_TIME),
    )

    messages = repo.get_messages_by_session_id(str(session.id))

    assert [(m.role, m.content) for m in messages] == [("user", "hello"), ("assistant", "hi")]
    assert all(m.session_id == str(session.id) for m in messages)


def test_get_messages_by_session_id_returns_empty_for_malformed_id(engine):
    assert repo.get_messages_by_session_id("not-a-uuid") == []


def test_add_message_persists_and_returns_message(engine):
    session = insert(engine, make_session())

    message = repo.add_message(str(session.id), ContextMessage(role="user", content="hello"))

    assert (message.session_id, message.role, message.content) == (str(session.id), "user", "hello")
    assert message.id is not None
    with Session(engine) as db:
        stored = db.exec(select(MessageRecord)).all()
    assert [(m.role, m.content) for m in stored] == [("user", "hello")]


def test_delete_session_removes_owned_session(engine):
    session = insert(engine, make_session())

    repo.delete_session(str(session.id), USER)

    with Session(engine) as db:
        assert db.get(SessionRecord, session.id) is None


def test_delete_session_ignores_sessions_owned_by_other_users(engine):
    session = insert(engine, make_session(user_id=OTHER_USER))

    repo.delete_session(str(session.id), USER)

    with Session(engine) as db:
        assert db.get(SessionRecord, session.id) is not None


def test_update_session_persists_state_including_generated_specialist(engine):
    session = insert(engine, make_session(updated_at=BASE_TIME))
    state = SessionState(
        app_type=AppType.API,
        schema={"context": {"api_name": "Billing"}},
        completed=True,
        domain_rules="custom rules",
        hints_map={"context.api_name": "name"},
    )

    repo.update_session(str(session.id), state)

    with Session(engine) as db:
        stored = db.get(SessionRecord, session.id)
    assert stored is not None
    assert stored.title == "Api: Billing"
    assert stored.app_type == "api"
    assert stored.completed is True
    assert stored.json_schema == {"context": {"api_name": "Billing"}}
    assert stored.domain_rules == "custom rules"
    assert stored.hints_map == {"context.api_name": "name"}
    assert stored.updated_at.replace(tzinfo=timezone.utc) > BASE_TIME


@pytest.mark.parametrize(
        ("state", "expected"),
        [
            (SessionState(app_type=AppType.UNKNOWN, schema={}), ""),
            (SessionState(app_type=AppType.WEB, schema={}), "Web"),
            (SessionState(app_type=AppType.WEB, schema={"context": {"app_name": "Portal"}}), "Web: Portal"),
            (SessionState(app_type=AppType.API, schema={"context": {"api_name": "Billing"}}), "Api: Billing"),
            (SessionState(app_type=AppType.API, schema={"context": {"app_name": "Wrong key"}}), "New Conversation"),
        ],
    )
def test_make_title_from_state(state, expected):
    assert repo.make_title_from_state(state) == expected


def test_db_to_session_state_returns_fallback_when_session_is_missing(engine):
    state = repo.db_to_session_state(USER, str(uuid.uuid4()))

    assert state.active_agent_name == "fallback"
    assert state.app_type == AppType.UNKNOWN


def test_db_to_session_state_returns_fallback_for_other_users_session(engine):
    session = insert(engine, make_session(user_id=OTHER_USER, app_type="web"))

    assert repo.db_to_session_state(USER, str(session.id)).active_agent_name == "fallback"


def test_db_to_session_state_maps_session_and_messages(engine):
    session = insert(
        engine,
        make_session(
            app_type="other",
            completed=True,
            json_schema={"type": "cli-tool"},
            domain_rules="cli rules",
            hints_map={"context.name": "tool name"},
        ),
    )
    insert(
        engine,
        MessageRecord(session_id=session.id, role="user", content="hello", created_at=BASE_TIME),
        MessageRecord(session_id=session.id, role="assistant", content="hi", created_at=BASE_TIME + timedelta(seconds=1)),
    )

    state = repo.db_to_session_state(USER, str(session.id))

    assert state.app_type == AppType.OTHER
    assert state.active_agent_name == AppType.OTHER
    assert state.completed is True
    assert state.schema == {"type": "cli-tool"}
    assert state.domain_rules == "cli rules"
    assert state.hints_map == {"context.name": "tool name"}
    assert [m.content for m in state.history] == ["hello", "hi"]


def test_db_to_session_state_defaults_new_session_to_unknown(engine):
    session = insert(engine, make_session())

    state = repo.db_to_session_state(USER, str(session.id))

    assert state.app_type == AppType.UNKNOWN
    assert state.schema == {}
    assert state.domain_rules == ""
    assert state.hints_map == {}


VALID_ID = str(uuid.uuid4())


@pytest.mark.parametrize(
    "operation",
    [
        lambda: repo.create_session(USER),
        lambda: repo.get_session_by_id(VALID_ID, USER),
        lambda: repo.list_sessions(USER),
        lambda: repo.get_messages_by_session_id(VALID_ID),
        lambda: repo.add_message(VALID_ID, ContextMessage("user", "hello")),
        lambda: repo.delete_session(VALID_ID, USER),
        lambda: repo.update_session(VALID_ID, SessionState()),
        lambda: repo.db_to_session_state(USER, VALID_ID),
    ],
)
def test_repository_operations_translate_sqlalchemy_errors_to_database_error(monkeypatch, operation):
    @contextmanager
    def broken_db():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        yield

    monkeypatch.setattr(repo, "get_db", broken_db)

    with pytest.raises(DatabaseError):
        operation()
