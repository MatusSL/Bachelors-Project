from __future__ import annotations

import httpx
import pytest
from langchain.messages import AIMessage, HumanMessage
from langchain_core.exceptions import LangChainException
from openai import APIConnectionError, APIStatusError

from backend.agents.runner import Runner
from backend.schemas.exceptions import AgentExecutionError


REQUEST = httpx.Request("POST", "http://localhost:1234/v1/chat/completions")


def connection_error() -> APIConnectionError:
    return APIConnectionError(request=REQUEST)


def status_error(code: int) -> APIStatusError:
    return APIStatusError("error", response=httpx.Response(code, request=REQUEST), body=None)


class Agent:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def invoke(self, payload):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_extract_content_returns_last_ai_message_string_content():
    runner = Runner()

    assert runner._extract_content({"messages": [HumanMessage("hello"), AIMessage("answer")]}) == "answer"


def test_extract_content_joins_list_content_items():
    runner = Runner()

    assert runner._extract_content({"messages": [AIMessage(content=["a", {"b": 1}])]} ) == "a {'b': 1}"


@pytest.mark.parametrize("response", [{}, {"messages": []}, {"messages": [HumanMessage("not ai")]}])
def test_extract_content_rejects_malformed_or_human_last_messages(response):
    runner = Runner()

    with pytest.raises(ValueError):
        runner._extract_content(response)


def test_invoke_agent_passes_human_message_payload_and_returns_content():
    runner = Runner()
    agent = Agent([{"messages": [AIMessage("ok")]}])

    assert runner.invoke_agent(agent, "hello") == "ok"
    assert agent.calls == 1


def test_invoke_agent_retries_connection_and_server_errors_then_succeeds(monkeypatch):
    sleeps: list[int] = []
    monkeypatch.setattr("backend.agents.runner.time.sleep", sleeps.append)
    runner = Runner()
    agent = Agent([connection_error(), status_error(503), {"messages": [AIMessage("ok")]}])

    assert runner.invoke_agent(agent, "hello") == "ok"
    assert agent.calls == 3
    assert sleeps == [1, 2]


def test_invoke_agent_raises_after_all_retryable_errors(monkeypatch):
    monkeypatch.setattr("backend.agents.runner.time.sleep", lambda _: None)
    runner = Runner()
    agent = Agent([connection_error(), connection_error(), connection_error()])

    with pytest.raises(AgentExecutionError):
        runner.invoke_agent(agent, "hello")
    assert agent.calls == 3


def test_invoke_agent_does_not_retry_client_errors():
    runner = Runner()
    agent = Agent([status_error(404)])

    with pytest.raises(AgentExecutionError):
        runner.invoke_agent(agent, "hello")
    assert agent.calls == 1


def test_invoke_agent_wraps_invalid_response_as_agent_execution_error():
    runner = Runner()
    agent = Agent([{"messages": []}])

    with pytest.raises(AgentExecutionError):
        runner.invoke_agent(agent, "hello")


def test_invoke_agent_does_not_retry_langchain_errors():
    runner = Runner()
    agent = Agent([LangChainException("bad chain")])

    with pytest.raises(AgentExecutionError):
        runner.invoke_agent(agent, "hello")
    assert agent.calls == 1


class Structured:
    def __init__(self, result):
        self.result = result
        self.inputs = []

    def invoke(self, messages):
        self.inputs.append(messages)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_invoke_structured_returns_parsed_output():
    runnable = Structured({"wants_checklist": True})

    assert Runner().invoke_structured(runnable, "hello") == {"wants_checklist": True}
    assert runnable.inputs[0][0].content == "hello"


def test_invoke_structured_rejects_missing_output():
    with pytest.raises(AgentExecutionError):
        Runner().invoke_structured(Structured(None), "hello")


def test_invoke_structured_wraps_validation_errors_without_retry():
    from pydantic import BaseModel, ValidationError

    class Model(BaseModel):
        flag: bool

    try:
        Model.model_validate({"flag": "not a bool"})
    except ValidationError as e:
        error = e

    runnable = Structured(error)
    with pytest.raises(AgentExecutionError):
        Runner().invoke_structured(runnable, "hello")
    assert len(runnable.inputs) == 1


class StreamingAgent:
    def __init__(self, attempts):
        self.attempts = list(attempts)
        self.calls = 0

    def stream(self, payload, stream_mode):
        assert stream_mode == "messages"
        self.calls += 1
        items = self.attempts.pop(0)

        def generate():
            for item in items:
                if isinstance(item, Exception):
                    raise item
                yield item, {}

        return generate()


def chunk(text: str):
    from langchain.messages import AIMessageChunk

    return AIMessageChunk(content=text)


def test_stream_agent_yields_model_text_and_skips_empty_chunks():
    agent = StreamingAgent([[chunk(""), chunk("Hel"), HumanMessage("ignored"), chunk("lo")]])

    assert list(Runner().stream_agent(agent, "hi")) == ["Hel", "lo"]


def test_stream_agent_retries_failures_before_the_first_token(monkeypatch):
    monkeypatch.setattr("backend.agents.runner.time.sleep", lambda _: None)
    agent = StreamingAgent([[connection_error()], [chunk("ok")]])

    assert list(Runner().stream_agent(agent, "hi")) == ["ok"]
    assert agent.calls == 2


def test_stream_agent_does_not_retry_after_output_started():
    agent = StreamingAgent([[chunk("partial"), connection_error()]])
    stream = Runner().stream_agent(agent, "hi")

    assert next(stream) == "partial"
    with pytest.raises(AgentExecutionError):
        next(stream)
    assert agent.calls == 1
