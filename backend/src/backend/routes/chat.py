import logging
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.core.auth import get_current_user_id
from backend.schemas.constants import ContextMessage
from backend.schemas.api import ChatRequest, ChatResponse
from backend.core.build_orchestrator import build_orchestrator
from backend.core.orchestrator import Orchestrator
from backend.core.session_repository import add_message, get_session_by_id
from backend.rate_limit import limiter
from backend.schemas.exceptions import (
    AgentExecutionError,
    DatabaseError,
    SessionLoadError,
    SessionUpdateError,
    MessageSaveError
)

logger = logging.getLogger(__name__)

router = APIRouter()


@lru_cache(maxsize=1)
def get_orchestrator() -> Orchestrator:
    return build_orchestrator()


@router.post("/chat", response_model=ChatResponse)
@limiter.limit("20/minute")
def chat_endpoint(
    request: Request,
    body: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> ChatResponse:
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
        user_message = add_message(
            session_id=body.session_id,
            message=ContextMessage(role="user", content=body.message)
        )
    except DatabaseError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to save message."
        )
    
    try:
        response = orchestrator.handle_message(
            user_id=user_id,
            session_id=body.session_id,
            user_input=body.message
        )
    
    except AgentExecutionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to execute agent."
        )

    except SessionLoadError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to load session."
        )
    
    except MessageSaveError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to save the message."
        )
    
    except SessionUpdateError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to update session."
        )

    except Exception:
        logger.exception("Unexpected error in chat_endpoint.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unexpected server error."
        )

    return ChatResponse(
        status=status.HTTP_200_OK,
        user_message=user_message,
        reply_message=response.reply_message,
        completed=response.completed,
    )