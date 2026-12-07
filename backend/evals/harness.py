from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from backend.core import orchestrator as orchestrator_module
from backend.core.orchestrator import Orchestrator
from backend.core.session_state import SessionState
from backend.schemas.constants import AppType, ContextMessage
from backend.schemas.db import MessageModel
from evals.scoring import ChecklistScore, FieldScore, score_checklist, score_fields

FORCE_MESSAGE = "That's enough, please generate the checklist now."


class InMemorySession:
    def __init__(self) -> None:
        self.state = SessionState()
        self.history: list[ContextMessage] = []

    def load(self, user_id: str, session_id: str) -> SessionState:
        app_type = self.state.app_type
        return SessionState(
            app_type=app_type,
            schema=self.state.schema,
            history=list(self.history),
            active_agent_name=app_type.value,
            completed=self.state.completed,
            domain_rules=self.state.domain_rules,
            hints_map=self.state.hints_map,
        )

    def add_message(self, session_id: str, message: ContextMessage) -> MessageModel:
        self.history.append(message)
        return MessageModel(session_id=session_id, role=message.role, content=message.content)

    def update(self, id: str, state: SessionState) -> None:
        self.state = state


@dataclass
class CaseResult:
    case_id: str
    expected_app_type: str
    app_type: str = ""
    turns: int = 0
    forced: bool = False
    seconds: float = 0.0
    fields: FieldScore | None = None
    checklist: ChecklistScore | None = None
    error: str | None = None
    transcript: list[ContextMessage] = field(default_factory=list)

    @property
    def routed_correctly(self) -> bool:
        return self.app_type == self.expected_app_type


def simulated_answer(case: dict[str, Any], asked_fields: list[str]) -> str:
    facts = case.get("facts", {})
    default = case.get("default_answer", "No.")
    answers = []
    for path in asked_fields:
        fact = facts.get(path)
        answers.append(fact["answer"] if fact else default)
    return " ".join(dict.fromkeys(answers))


def all_leaf_fields(schema: dict, prefix: str = "") -> list[str]:
    paths = []
    for key, value in schema.items():
        if key.startswith("_"):
            continue
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            paths.extend(all_leaf_fields(value, path))
        else:
            paths.append(path)
    return paths


def run_case(orchestrator: Orchestrator, case: dict[str, Any]) -> CaseResult:
    session = InMemorySession()
    orchestrator_module.db_to_session_state = session.load
    orchestrator_module.add_message = session.add_message
    orchestrator_module.update_session = session.update

    result = CaseResult(case_id=case["id"], expected_app_type=case["expected_app_type"])
    max_turns = case.get("max_turns", 30)
    user_input = case["description"]
    checklist = ""
    started = time.monotonic()

    try:
        for turn_number in range(1, max_turns + 2):
            if turn_number > max_turns:
                user_input = FORCE_MESSAGE
                result.forced = True

            session.add_message("eval", ContextMessage("user", user_input))
            turn = orchestrator.prepare_turn("eval", "eval", user_input)
            if turn is None:
                raise RuntimeError("Orchestrator returned no turn")

            if turn.kind == "checklist":
                reply = orchestrator.checklist_generator.generate(**turn.reply_args)
            else:
                reply = orchestrator.conversational_agent.reply(**turn.reply_args)
            orchestrator.finish_turn(turn, reply)
            result.turns = turn_number

            if turn.kind == "checklist":
                checklist = reply
                break

            asked = [q["field"] for q in turn.reply_args["missing_questions"]]
            user_input = simulated_answer(case, asked)

    except Exception as e:
        result.error = f"{type(e).__name__}: {e}"

    result.seconds = time.monotonic() - started
    result.app_type = session.state.app_type.value if session.state.app_type != AppType.UNKNOWN else "unknown"
    result.transcript = session.history

    expected_fields = {path: fact["value"] for path, fact in case.get("facts", {}).items() if "value" in fact}
    result.fields = score_fields(expected_fields, session.state.schema, all_leaf_fields(session.state.schema))
    result.checklist = score_checklist(case.get("expected_checklist", []), checklist)
    return result
