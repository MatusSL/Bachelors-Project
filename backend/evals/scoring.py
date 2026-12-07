from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.core.checklist_parser import parse_checklist

PRIORITY_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def get_path(schema: dict, path: str) -> Any:
    current: Any = schema
    for key in path.split("."):
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def is_empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def _text(value: Any) -> str:
    return str(value).strip().lower()


def values_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool):
        return actual is expected

    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        actual_items = [_text(a) for a in actual]
        return all(any(_text(e) in a or a in _text(e) for a in actual_items) for e in expected)

    if is_empty(actual) or isinstance(actual, (bool, list)):
        return False
    expected_text, actual_text = _text(expected), _text(actual)
    return expected_text in actual_text or actual_text in expected_text


@dataclass
class FieldScore:
    expected: int = 0
    filled: int = 0
    correct: int = 0
    wrong: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    spurious: list[str] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return self.correct / self.filled if self.filled else 0.0

    @property
    def recall(self) -> float:
        return self.correct / self.expected if self.expected else 0.0


def score_fields(expected: dict[str, Any], schema: dict, all_fields: list[str]) -> FieldScore:
    score = FieldScore(expected=len(expected))

    for path, value in expected.items():
        actual = get_path(schema, path)
        if is_empty(actual):
            score.missing.append(path)
            continue
        score.filled += 1
        if values_match(value, actual):
            score.correct += 1
        else:
            score.wrong.append(f"{path}: expected {value!r}, got {actual!r}")

    for path in all_fields:
        if path not in expected and get_path(schema, path) is True:
            score.spurious.append(path)

    return score


@dataclass
class ChecklistScore:
    expected: int = 0
    covered: int = 0
    at_priority: int = 0
    items: int = 0
    missing: list[str] = field(default_factory=list)

    @property
    def coverage(self) -> float:
        return self.covered / self.expected if self.expected else 0.0

    @property
    def priority_accuracy(self) -> float:
        return self.at_priority / self.expected if self.expected else 0.0


def score_checklist(expected: list[dict], checklist: str) -> ChecklistScore:
    rows = parse_checklist(checklist)
    score = ChecklistScore(expected=len(expected), items=len(rows))

    for item in expected:
        keywords = [k.lower() for k in item["any_of"]]
        matches = [priority for priority, text in rows if any(k in text.lower() for k in keywords)]
        if not matches:
            score.missing.append(" / ".join(item["any_of"]))
            continue
        score.covered += 1
        best = min(PRIORITY_RANK[p] for p in matches)
        if best <= PRIORITY_RANK[item["priority"]]:
            score.at_priority += 1

    return score
