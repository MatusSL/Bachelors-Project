from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.core.auth import get_current_user_id
from backend.core.orchestrator import PreparedTurn
from backend.core.session_state import SessionState
from backend.routes import chat
from backend.schemas.constants import OrchestratorResponse
from backend.schemas.db import MessageModel, SessionModel
from backend.schemas.exceptions import AgentExecutionError, MessageSaveError


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


class StreamingOrchestrator:
    def __init__(self, tokens=("Hel", "lo"), stream_error=None, finish_error=None, prepare_result="turn"):
        self.tokens = tokens
        self.stream_error = stream_error
        self.finish_error = finish_error
        self.prepare_result = prepare_result
        self.finished_with: list[str] = []

    def prepare_turn(self, user_id, session_id, user_input):
        if self.prepare_result is None:
            return None
        return PreparedTurn(session_id=session_id, state=SessionState(), kind="conversation")

    def stream_reply(self, turn):
        yield from self.tokens
        if self.stream_error:
            raise self.stream_error

    def finish_turn(self, turn, reply):
        if self.finish_error:
            raise self.finish_error
        self.finished_with.append(reply)
        return OrchestratorResponse(
            reply_message=MessageModel(session_id=turn.session_id, role="assistant", content=reply),
            completed=False,
        )


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setattr(
        chat,
        "get_session_by_id",
        lambda session_id, user_id: SessionModel(id=session_id, title="", app_type=None, completed=False, json_schema=None),
    )
    monkeypatch.setattr(
        chat,
        "add_message",
        lambda session_id, message: MessageModel(session_id=session_id, role=message.role, content=message.content),
    )

    def build(orchestrator):
        app = FastAPI()
        app.include_router(chat.router, prefix="/api")
        app.dependency_overrides[get_current_user_id] = lambda: "u1"
        app.dependency_overrides[chat.get_orchestrator] = lambda: orchestrator
        return TestClient(app)

    return build


def post(client):
    return client.post("/api/chat/stream", json={"session_id": "s1", "message": "hi"})


def test_stream_sends_user_message_tokens_and_done(make_client):
    orchestrator = StreamingOrchestrator()

    response = post(make_client(orchestrator))
    events = parse_sse(response.text)

    assert response.headers["content-type"].startswith("text/event-stream")
    assert [name for name, _ in events] == ["user_message", "token", "token", "done"]
    assert events[0][1]["content"] == "hi"
    assert "".join(data["text"] for name, data in events if name == "token") == "Hello"
    assert events[-1][1]["reply_message"]["content"] == "Hello"
    assert orchestrator.finished_with == ["Hello"]


@pytest.mark.parametrize(
    ("orchestrator", "detail"),
    [
        (StreamingOrchestrator(stream_error=AgentExecutionError()), "Failed to execute agent."),
        (StreamingOrchestrator(finish_error=MessageSaveError()), "Failed to save the message."),
        (StreamingOrchestrator(stream_error=RuntimeError("boom")), "Unexpected server error."),
    ],
)
def test_stream_reports_failures_as_error_event_without_saving(make_client, orchestrator, detail):
    events = parse_sse(post(make_client(orchestrator)).text)

    assert events[-1] == ("error", {"detail": detail})
    assert orchestrator.finished_with == []


def test_stream_returns_404_when_session_state_is_missing(make_client):
    response = post(make_client(StreamingOrchestrator(prepare_result=None)))

    assert response.status_code == 404


def test_stream_rejects_unknown_session(make_client, monkeypatch):
    monkeypatch.setattr(chat, "get_session_by_id", lambda session_id, user_id: None)

    assert post(make_client(StreamingOrchestrator())).status_code == 404
