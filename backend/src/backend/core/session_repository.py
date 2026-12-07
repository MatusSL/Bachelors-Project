import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import List

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session as DBSession
from sqlmodel import col, delete, select, update

from backend.core.session_state import SessionState
from backend.database.connection import get_db
from backend.schemas.constants import AppType, ContextMessage
from backend.schemas.db import (
    MessageModel,
    MessageRecord,
    SessionModel,
    SessionRecord,
    utc_now,
)
from backend.schemas.exceptions import DatabaseError


logger = logging.getLogger(__name__)


def get_session_state_fallback() -> SessionState:
    return SessionState(
        app_type=AppType.UNKNOWN,
        schema={},
        history=[],
        active_agent_name="fallback",
        completed=False
    )


@contextmanager
def db_operation(action: str) -> Iterator[DBSession]:
    try:
        with get_db() as db:
            yield db
    except SQLAlchemyError as e:
        logger.error("Database error while %s.", action, exc_info=e)
        raise DatabaseError() from e


def parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def find_session(db: DBSession, session_id: str, user_id: str) -> SessionRecord | None:
    session_uuid = parse_uuid(session_id)
    user_uuid = parse_uuid(user_id)
    if session_uuid is None or user_uuid is None:
        return None

    statement = select(SessionRecord).where(
        SessionRecord.id == session_uuid,
        SessionRecord.user_id == user_uuid,
    )
    return db.exec(statement).first()


def load_messages(db: DBSession, session_id: uuid.UUID) -> List[MessageRecord]:
    statement = (
        select(MessageRecord)
        .where(MessageRecord.session_id == session_id)
        .order_by(col(MessageRecord.created_at))
    )
    return list(db.exec(statement).all())


def to_session_model(record: SessionRecord) -> SessionModel:
    return SessionModel(
        id=str(record.id),
        title=record.title,
        app_type=AppType(record.app_type) if record.app_type else None,
        completed=record.completed,
        json_schema=record.json_schema,
        user_id=str(record.user_id),
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def to_message_model(record: MessageRecord) -> MessageModel:
    return MessageModel(
        id=str(record.id),
        session_id=str(record.session_id),
        role=record.role,
        content=record.content,
        created_at=record.created_at,
    )


def create_session(user_id: str) -> SessionModel:
    with db_operation("creating a session") as db:
        record = SessionRecord(user_id=uuid.UUID(user_id))
        db.add(record)
        db.commit()
        return to_session_model(record)


def get_session_by_id(id: str, user_id: str) -> SessionModel | None:
    with db_operation(f"fetching session {id}") as db:
        record = find_session(db, id, user_id)
        return to_session_model(record) if record else None


def list_sessions(user_id: str) -> List[SessionModel]:
    user_uuid = parse_uuid(user_id)
    if user_uuid is None:
        return []

    with db_operation("listing sessions") as db:
        statement = (
            select(SessionRecord)
            .where(SessionRecord.user_id == user_uuid)
            .order_by(col(SessionRecord.updated_at).desc())
        )
        return [to_session_model(r) for r in db.exec(statement).all()]


def get_messages_by_session_id(session_id: str) -> List[MessageModel]:
    session_uuid = parse_uuid(session_id)
    if session_uuid is None:
        return []

    with db_operation(f"fetching messages for session {session_id}") as db:
        return [to_message_model(r) for r in load_messages(db, session_uuid)]


def add_message(session_id: str, message: ContextMessage) -> MessageModel:
    with db_operation(f"adding a {message.role} message to session {session_id}") as db:
        record = MessageRecord(
            session_id=uuid.UUID(session_id),
            role=message.role,
            content=message.content,
        )
        db.add(record)
        db.commit()
        return to_message_model(record)


def delete_session(session_id: str, user_id: str) -> None:
    session_uuid = parse_uuid(session_id)
    user_uuid = parse_uuid(user_id)
    if session_uuid is None or user_uuid is None:
        return

    with db_operation(f"deleting session {session_id}") as db:
        db.exec(
            delete(SessionRecord).where(
                col(SessionRecord.id) == session_uuid,
                col(SessionRecord.user_id) == user_uuid,
            )
        )
        db.commit()


def update_session(id: str, state: SessionState) -> None:
    session_uuid = parse_uuid(id)
    if session_uuid is None:
        return

    with db_operation(f"updating session {id}") as db:
        db.exec(
            update(SessionRecord)
            .where(col(SessionRecord.id) == session_uuid)
            .values(
                title=make_title_from_state(state),
                app_type=state.app_type.value,
                completed=state.completed,
                json_schema=state.schema,
                domain_rules=state.domain_rules or None,
                hints_map=state.hints_map or None,
                updated_at=utc_now(),
            )
        )
        db.commit()


def db_to_session_state(user_id: str, id: str) -> SessionState:
    with db_operation(f"loading state for session {id}") as db:
        record = find_session(db, id, user_id)
        if record is None:
            return get_session_state_fallback()

        messages = load_messages(db, record.id)

    app_type = AppType(record.app_type) if record.app_type else AppType.UNKNOWN

    return SessionState(
        app_type=app_type,
        schema=record.json_schema or {},
        history=[ContextMessage(role=m.role, content=m.content) for m in messages],
        active_agent_name=app_type,
        completed=record.completed,
        domain_rules=record.domain_rules or "",
        hints_map=record.hints_map or {},
    )


def make_title_from_state(state: SessionState) -> str:
    app_type = state.app_type
    if app_type == AppType.UNKNOWN:
        type = ""
    else:
        type = app_type.capitalize()

    context = state.schema.get("context", {})
    if context == {}:
        return type

    type += ": "
    if app_type == AppType.API:
        suffix = "api_name"
    else:
        suffix = "app_name"

    app_name = context.get(suffix, None)
    if app_name is not None:
        return type + app_name

    return "New Conversation"
