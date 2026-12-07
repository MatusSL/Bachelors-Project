import json
import logging
from typing import List

from backend.schemas.exceptions import AgentExecutionError
from langchain_core.runnables import Runnable

from backend.agents.runner import Runner
from backend.schemas.constants import Schema


logger = logging.getLogger(__name__)


GENERATED_SCHEMA_FORMAT = {
    "title": "generated_schema",
    "type": "object",
    "properties": {"type": {"type": "string"}},
    "required": ["type"],
    "additionalProperties": True,
}


class SchemaGenerator:
    def __init__(self, agent: Runnable, runner: Runner) -> None:
        self.runner = runner
        self.agent = agent

    def generate_schema(
        self, schemas: List[Schema], project_description: str
    ) -> Schema:
        prompt = f"""
            You are a system that generates JSON schemas.

            Existing schemas:
            {json.dumps(schemas, indent=2)}

            User project description:
            {project_description}

            Task:
            Create a new schema following the same structure.

            Rules:
            - Include a "type" field
            - Match structure of existing schemas
            """
        try:
            return self.runner.invoke_structured(self.agent, prompt)
        except AgentExecutionError:
            logger.error("Failed to generate schema due to agent execution error.")
            raise
