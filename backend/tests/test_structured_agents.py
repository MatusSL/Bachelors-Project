from __future__ import annotations

import pytest

from backend.agents.hints_generator import FieldHint, GeneratedHints, HintsGenerator
from backend.agents.intent_detector import ChecklistIntent, IntentDetector
from backend.agents.router_agent import RouterDecision, RouterService
from backend.agents.schema_generator import SchemaGenerator
from backend.schemas.constants import AppType


class StubRunner:
    def __init__(self, result) -> None:
        self.result = result
        self.prompts: list[str] = []

    def invoke_structured(self, runnable, prompt: str):
        self.prompts.append(prompt)
        return self.result


@pytest.mark.parametrize(
    ("label", "expected"),
    [("WEB", AppType.WEB), ("API", AppType.API), ("OTHER", AppType.OTHER), ("UNKNOWN", AppType.UNKNOWN)],
)
def test_router_maps_decision_to_app_type(label, expected):
    runner = StubRunner(RouterDecision(app_type=label))

    assert RouterService(runner, object()).detect_app_type("a CRM in the browser") == expected
    assert "a CRM in the browser" in runner.prompts[0]


@pytest.mark.parametrize("wants", [True, False])
def test_intent_detector_returns_flag(wants):
    runner = StubRunner(ChecklistIntent(wants_checklist=wants))

    assert IntentDetector(runner, object()).wants_checklist("generate it now") is wants


def test_hints_generator_returns_hint_map():
    runner = StubRunner(GeneratedHints(hints=[FieldHint(field="context.name", description="tool name")]))

    hints = HintsGenerator(agent=object(), runner=runner).generate_hints({"type": "cli", "context": {"name": ""}})

    assert hints == {"context.name": "tool name"}


def test_schema_generator_returns_generated_schema():
    runner = StubRunner({"type": "cli-tool", "context": {"name": ""}})

    schema = SchemaGenerator(agent=object(), runner=runner).generate_schema([], "a CLI tool")

    assert schema["type"] == "cli-tool"


def test_build_orchestrator_wires_structured_output(monkeypatch):
    from types import SimpleNamespace

    from backend.core import build_orchestrator, llm

    settings = SimpleNamespace(
        llm_base_url="http://localhost:1234/v1",
        llm_api_key="test",
        llm_fast_model="fast",
        llm_reasoning_model="reasoning",
    )
    monkeypatch.setattr(llm, "get_settings", lambda: settings)
    monkeypatch.setattr(build_orchestrator, "get_settings", lambda: settings)

    orchestrator = build_orchestrator.build_orchestrator()

    assert orchestrator.router_service is not None
    assert orchestrator.validation_service is not None
