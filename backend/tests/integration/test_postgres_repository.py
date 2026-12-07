import uuid

from sqlmodel import Session, select

from backend.core import session_repository as repo
from backend.core import user_repository
from backend.core.session_state import SessionState
from backend.schemas.constants import AppType, ContextMessage
from backend.schemas.db import MessageRecord, RefreshTokenRecord, SessionRecord, utc_now


def make_user(email: str = "ada@example.com") -> str:
    return str(user_repository.create_user(email, "hash").id)


def test_session_round_trip_preserves_nested_jsonb(engine):
    user_id = make_user()
    session = repo.create_session(user_id)
    schema = {"type": "web-application", "context": {"app_name": "Atlas", "tags": ["a", "b"], "is_public": True}}

    repo.add_message(session.id, ContextMessage("user", "hello"))
    repo.add_message(session.id, ContextMessage("assistant", "hi"))
    repo.update_session(
        session.id,
        SessionState(app_type=AppType.OTHER, schema=schema, completed=True, domain_rules="rules", hints_map={"a": "b"}),
    )

    state = repo.db_to_session_state(user_id, session.id)

    assert state.schema == schema
    assert state.app_type == AppType.OTHER
    assert state.domain_rules == "rules"
    assert state.hints_map == {"a": "b"}
    assert [m.content for m in state.history] == ["hello", "hi"]


def test_sessions_are_scoped_to_their_owner(engine):
    owner, intruder = make_user("owner@example.com"), make_user("intruder@example.com")
    session = repo.create_session(owner)

    assert repo.get_session_by_id(session.id, intruder) is None
    assert repo.list_sessions(intruder) == []
    repo.delete_session(session.id, intruder)
    assert repo.get_session_by_id(session.id, owner) is not None


def test_deleting_a_session_cascades_to_messages(engine):
    user_id = make_user()
    session = repo.create_session(user_id)
    repo.add_message(session.id, ContextMessage("user", "hello"))

    repo.delete_session(session.id, user_id)

    with Session(engine) as db:
        assert db.exec(select(MessageRecord)).all() == []


def test_deleting_a_user_cascades_to_sessions_and_tokens(engine):
    user_id = make_user()
    repo.create_session(user_id)
    user_repository.store_refresh_token(uuid.UUID(user_id), "hash", utc_now())

    with Session(engine) as db:
        db.delete(db.get(user_repository.UserRecord, uuid.UUID(user_id)))
        db.commit()
        assert db.exec(select(SessionRecord)).all() == []
        assert db.exec(select(RefreshTokenRecord)).all() == []


def test_sessions_list_newest_first(engine):
    user_id = make_user()
    first = repo.create_session(user_id)
    second = repo.create_session(user_id)
    repo.update_session(first.id, SessionState())

    assert [s.id for s in repo.list_sessions(user_id)] == [first.id, second.id]
