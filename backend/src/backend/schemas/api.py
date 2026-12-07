from typing import Literal

from backend.schemas.db import MessageModel, SessionModel
from pydantic import BaseModel, EmailStr, Field, field_validator


class CreateSessionResponse(BaseModel):
    session: SessionModel


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    status: Literal[200]
    user_message: MessageModel
    reply_message: MessageModel
    completed: bool


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, email: str) -> str:
        return email.strip().lower()


class UserOut(BaseModel):
    id: str
    email: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut
