import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal

from backend.agents.specialist.base_agent import BaseSpecialistAgent
from backend.agents.specialist.other_agent import OtherAgent
from backend.core.agent_registry import AgentRegistry
from backend.core.session_manager import EXCLUDED_BLOCKS, SessionManager
from backend.core.session_state import SessionState
from backend.schemas.constants import (
    AppType,
    ContextMessage,
    OrchestratorResponse,
    Schema,
)
from backend.schemas.db import MessageModel
from backend.core.session_repository import (
    db_to_session_state,
    update_session,
    add_message,
)
from backend.schemas.exceptions import (
    DatabaseError,
    SessionUpdateError,
    MessageSaveError,
    SessionLoadError,
)
from backend.schemas.services import OrchestratorServices


logger = logging.getLogger(__name__)

MAX_QUESTIONS_PER_TURN = 2


@dataclass
class PreparedTurn:
    session_id: str
    state: SessionState
    kind: Literal["conversation", "checklist"]
    reply_args: Dict[str, Any] = field(default_factory=dict)


class Orchestrator:
    def __init__(self, services: OrchestratorServices) -> None:
        self.runner = services.runner
        self.router_service = services.router_service
        self.intent_detector = services.intent_detector
        self.conversational_agent = services.conversational_agent
        self.validation_service = services.validation_service
        self.specialist_generator = services.specialist_generator
        self.checklist_generator = services.checklist_generator
        self.registry = AgentRegistry()
        self.session_manager = SessionManager(services.schema_dir)

    def handle_message(self, user_id: str, session_id: str, user_input: str) -> OrchestratorResponse:
        turn = self.prepare_turn(user_id, session_id, user_input)
        if turn is None:
            return self.get_orchestrator_response_fallback()

        if turn.kind == "checklist":
            reply = self.checklist_generator.generate(**turn.reply_args)
        else:
            reply = self.conversational_agent.reply(**turn.reply_args)

        return self.finish_turn(turn, reply)

    def stream_reply(self, turn: PreparedTurn) -> Iterator[str]:
        if turn.kind == "checklist":
            return self.checklist_generator.stream(**turn.reply_args)
        return self.conversational_agent.stream_reply(**turn.reply_args)

    def prepare_turn(self, user_id: str, session_id: str, user_input: str) -> PreparedTurn | None:
        try:
            state = db_to_session_state(user_id, session_id)

        except DatabaseError as e:
            raise SessionLoadError() from e

        if state.active_agent_name == "fallback":
            return None

        if state.app_type == AppType.UNKNOWN:
            self.handle_unknown_app(user_input, state)

        specialist = self.get_specialist(state)

        prev_block = self.session_manager.get_next_block(state.schema)
        prev_missing_fields = self.session_manager.find_missing_fields(prev_block)
        prev_missing_questions = self.get_missing_questions(
            specialist, prev_missing_fields
        )

        updates = self.get_updates(state, prev_missing_questions)

        logger.debug(self.normalized("UPDATES", str(updates)))

        self.merge_updates_with_schema(state, updates)

        next_block = self.session_manager.get_next_block(state.schema)
        missing_fields = self.session_manager.find_missing_fields(next_block)
        missing_questions = self.get_missing_questions(specialist, missing_fields)

        logger.debug(self.normalized("MISSING QUESTIONS", str(missing_questions)))

        force = bool(missing_questions) and self.intent_detector.wants_checklist(
            user_input
        )

        if not missing_questions or force:
            state.completed = True
            unknown_fields = self.get_unknown_fields(state.schema) if force else []
            return PreparedTurn(
                session_id=session_id,
                state=state,
                kind="checklist",
                reply_args=dict(
                    schema=state.schema,
                    domain_rules=specialist.get_domain_rules(),
                    risk_rules=specialist.get_risk_rules(),
                    priority_map=specialist.get_priority_map(),
                    unknown_fields=unknown_fields,
                ),
            )

        history_without_last_user = (
            state.history[:-1]
            if state.history and state.history[-1].role == "user"
            else state.history
        )
        return PreparedTurn(
            session_id=session_id,
            state=state,
            kind="conversation",
            reply_args=dict(
                domain_rules=specialist.get_domain_rules(),
                schema=state.schema,
                missing_questions=missing_questions[:MAX_QUESTIONS_PER_TURN],
                history=history_without_last_user,
                user_input=user_input,
            ),
        )

    def finish_turn(self, turn: PreparedTurn, reply: str) -> OrchestratorResponse:
        try:
            response = add_message(turn.session_id, ContextMessage(role="assistant", content=reply))
        except DatabaseError as e:
            raise MessageSaveError() from e

        try:
            update_session(id=turn.session_id, state=turn.state)
        except DatabaseError as e:
            raise SessionUpdateError() from e

        return OrchestratorResponse(reply_message=response, completed=turn.state.completed)

    def handle_unknown_app(self, user_input: str, state: SessionState) -> None:
        app_type = self.router_service.detect_app_type(user_input)
        state.app_type = app_type
        logger.debug(f"\n{app_type=}\n")

        specialist = self.registry.get(app_type)
        schema = self.session_manager.get_schema(specialist.schema_file)

        if schema is None:
            new_specialist_definition = self.specialist_generator.generate_specialist(
                project_description=user_input,
                schemas=self.session_manager.load_all_schemas(),
            )

            state.app_type = AppType.OTHER
            state.schema = new_specialist_definition.schema
            state.active_agent_name = state.schema["type"]
            state.domain_rules = new_specialist_definition.domain_rules
            state.hints_map = new_specialist_definition.hints_map

        else:
            state.schema = schema
            state.active_agent_name = app_type.value

    def get_specialist(self, state: SessionState) -> BaseSpecialistAgent:
        if state.app_type == AppType.OTHER:
            return OtherAgent(domain_rules=state.domain_rules, hints_map=state.hints_map)

        return self.registry.get(state.app_type)

    def get_updates(
        self, state: SessionState, missing_questions: List[Dict] | None = None
    ) -> Schema:
        updates = self.validation_service.extract_updates(
            history=state.history,
            schema=state.schema,
            missing_questions=missing_questions,
        )

        return updates

    def merge_updates_with_schema(self, state: SessionState, updates: Schema) -> None:
        state.schema = self.session_manager.merge_updates(
            schema=state.schema,
            updates=updates,
        )

    def get_unknown_fields(self, schema: Schema) -> List[str]:
        missing = self.session_manager.find_missing_fields(schema)
        return [
            path for path in missing if path.split(".")[0] not in EXCLUDED_BLOCKS
        ]

    def get_missing_questions(
        self, specialist: BaseSpecialistAgent, missing_fields: List[str]
    ):
        return [
            {
                "field": field,
                "question_hint": specialist.get_hints_map().get(
                    field, "describe this field"
                ),
            }
            for field in missing_fields
        ]

    def get_orchestrator_response_fallback(self) -> OrchestratorResponse:
        return OrchestratorResponse(
            reply_message=MessageModel(
                session_id="0",
                role="",
                content="",
            ),
            completed=False,
        )
    
    def normalized(self, title: str, text: str) -> str:
        markdown = "------"

        header = f"\n{markdown} {title} {markdown}\n"
        body = str(text)
        footer = f"\n{markdown}{"-" * (len(title) + 2)}{markdown}\n"

        return header + body + footer
