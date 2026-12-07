from backend.agents.specialist.base_agent import BaseSpecialistAgent
from backend.schemas.constants import AppType, Hints


class OtherAgent(BaseSpecialistAgent):
    app_type = AppType.OTHER
    schema_file = "other.json"

    def __init__(self, domain_rules: str = "", hints_map: Hints | None = None) -> None:
        self.domain_rules = domain_rules
        self.hints_map = hints_map or {}
