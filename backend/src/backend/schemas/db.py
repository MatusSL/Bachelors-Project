import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel
from pydantic import Field as PydanticField
from sqlalchemy import JSON, DateTime, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from backend.schemas.constants import AppType, Schema


JSONType = JSON().with_variant(JSONB(), "postgresql")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UserRecord(SQLModel, table=True):
    __tablename__ = "users"  # type: ignore[assignment]

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(unique=True)
    password_hash: str
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))


class RefreshTokenRecord(SQLModel, table=True):
    __tablename__ = "refresh_tokens"  # type: ignore[assignment]

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    token_hash: str = Field(unique=True)
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    revoked_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))


class SessionRecord(SQLModel, table=True):
    __tablename__ = "sessions"  # type: ignore[assignment]
    __table_args__ = (Index("ix_sessions_user_id_updated_at", "user_id", text("updated_at DESC")),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", ondelete="CASCADE")
    title: str = ""
    app_type: str | None = None
    completed: bool = False
    json_schema: dict[str, Any] | None = Field(default=None, sa_type=JSONType)
    domain_rules: str | None = Field(default=None, sa_type=Text)
    hints_map: dict[str, str] | None = Field(default=None, sa_type=JSONType)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))


class MessageRecord(SQLModel, table=True):
    __tablename__ = "messages"  # type: ignore[assignment]
    __table_args__ = (Index("ix_messages_session_id_created_at", "session_id", "created_at"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    session_id: uuid.UUID = Field(foreign_key="sessions.id", ondelete="CASCADE")
    role: str
    content: str = Field(sa_type=Text)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))


class SessionModel(BaseModel):
    id: str
    title: str
    app_type: AppType | None
    completed: bool
    json_schema: Schema | None
    user_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MessageModel(BaseModel):
    id: str | None = None
    session_id: str
    role: str
    content: str
    created_at: datetime = PydanticField(default_factory=utc_now)
