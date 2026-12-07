import json
import logging
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from backend.core.auth import get_current_user_id
from backend.core.build_orchestrator import build_orchestrator
from backend.core.orchestrator import Orchestrator, PreparedTurn
from backend.core.session_repository import add_message, get_session_by_id
from backend.rate_limit import limiter
from backend.schemas.api import ChatRequest, ChatResponse
from backend.schemas.constants import ContextMessage
from backend.schemas.db import MessageModel
from backend.schemas.exceptions import (
    AgentExecutionError,
    DatabaseError,
    MessageSaveError,
    SessionLoadError,
    SessionUpdateError,
)

logger = logging.getLogger(__name__)

router = APIRouter()

ORCHESTRATOR_ERRORS: dict[type[Exception], str] = {
    AgentExecutionError: "Failed to execute agent.",
    SessionLoadError: "Failed to load session.",
    MessageSaveError: "Failed to save the message.",
    SessionUpdateError: "Failed to update session.",
}
UNEXPECTED_ERROR = "Unexpected server error."


@lru_cache(maxsize=1)
def get_orchestrator() -> Orchestrator:
    return build_orchestrator()


def error_detail(error: Exception) -> tuple[int, str]:
    for error_type, detail in ORCHESTRATOR_ERRORS.items():
        if isinstance(error, error_type):
            return status.HTTP_503_SERVICE_UNAVAILABLE, detail
    logger.exception("Unexpected error while handling a chat message.", exc_info=error)
    return status.HTTP_500_INTERNAL_SERVER_ERROR, UNEXPECTED_ERROR


def save_user_message(body: ChatRequest, user_id: str) -> MessageModel:
    try:
        session = get_session_by_id(body.session_id, user_id)
    except DatabaseError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable."
        )

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found."
        )

    try:
        return add_message(
            session_id=body.session_id,
            message=ContextMessage(role="user", content=body.message)
        )
    except DatabaseError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to save message."
        )


@router.post("/chat", response_model=ChatResponse)
@limiter.limit("20/minute")
def chat_endpoint(
    request: Request,
    body: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> ChatResponse:
    user_message = save_user_message(body, user_id)

    try:
        response = orchestrator.handle_message(
            user_id=user_id,
            session_id=body.session_id,
            user_input=body.message
        )
    except Exception as e:
        status_code, detail = error_detail(e)
        raise HTTPException(status_code=status_code, detail=detail)

    return ChatResponse(
        status=status.HTTP_200_OK,
        user_message=user_message,
        reply_message=response.reply_message,
        completed=response.completed,
    )


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def stream_events(
    orchestrator: Orchestrator, turn: PreparedTurn, user_message: MessageModel
) -> Iterator[str]:
    yield sse("user_message", user_message.model_dump())

    parts: list[str] = []
    try:
        for token in orchestrator.stream_reply(turn):
            parts.append(token)
            yield sse("token", {"text": token})

        response = orchestrator.finish_turn(turn, "".join(parts))
    except Exception as e:
        _, detail = error_detail(e)
        yield sse("error", {"detail": detail})
        return

    yield sse("done", {
        "reply_message": response.reply_message.model_dump(),
        "completed": response.completed,
    })


@router.post("/chat/stream")
@limiter.limit("20/minute")
def chat_stream_endpoint(
    request: Request,
    body: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> StreamingResponse:
    user_message = save_user_message(body, user_id)

    try:
        turn = orchestrator.prepare_turn(user_id, body.session_id, body.message)
    except Exception as e:
        status_code, detail = error_detail(e)
        raise HTTPException(status_code=status_code, detail=detail)

    if turn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    return StreamingResponse(
        stream_events(orchestrator, turn, user_message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
