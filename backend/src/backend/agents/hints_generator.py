import json
import logging

from pydantic import BaseModel

from backend.schemas.exceptions import AgentExecutionError
from langchain_core.runnables import Runnable

from backend.agents.runner import Runner
from backend.schemas.constants import Hints, Schema

from backend.agents.specialist.api_agent import api_hints_map
from backend.agents.specialist.desktop_agent import desktop_hints_map
from backend.agents.specialist.mobile_agent import mobile_hints_map
from backend.agents.specialist.web_agent import web_hints_map


logger = logging.getLogger(__name__)


class FieldHint(BaseModel):
    field: str
    description: str


class GeneratedHints(BaseModel):
    hints: list[FieldHint]


class HintsGenerator:
    def __init__(self, agent: Runnable, runner: Runner) -> None:
        self.runner = runner
        self.agent = agent

    def generate_hints(self, new_schema: Schema) -> Hints:
        existing_hints = [
            api_hints_map,
            desktop_hints_map,
            mobile_hints_map,
            web_hints_map,
        ]

        prompt = f"""
            You are a system that generates field-level hints for a JSON schema.

            Existing hints (reference patterns):
            {json.dumps(existing_hints, indent=2)}

            New schema:
            {json.dumps(new_schema, indent=2)}

            Task:
            Generate a hints map for the new schema.

            Requirements:
            - "hints" has one entry per field: its path and a description
            - Field paths must use dot notation (e.g., "context.app_name", "auth.type")
            - Each value must be a short, clear description of what the field represents
            - Reuse naming and style patterns from existing hints where possible
            - Cover all relevant fields in the schema

            """

        try:
            result: GeneratedHints = self.runner.invoke_structured(self.agent, prompt)
        except AgentExecutionError:
            logger.error("Failed to generate hints due to agent execution error.")
            raise

        return {hint.field: hint.description for hint in result.hints}
