from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.harness import FORCE_MESSAGE, all_leaf_fields, run_case, simulated_answer
from evals.scoring import score_checklist, score_fields, values_match
from tests.test_orchestrator import build_harness

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


@pytest.mark.parametrize(
    ("expected", "actual", "match"),
    [
        (True, True, True),
        (True, False, False),
        (False, None, False),
        ("Gemstone Market", "gemstone market", True),
        ("REST", "REST API", True),
        ("REST", "GraphQL", False),
        (["email", "Google"], ["Email/password", "Google OAuth"], True),
        (["email", "Google"], ["Email"], False),
        ("Atlas", True, False),
    ],
)
def test_values_match(expected, actual, match):
    assert values_match(expected, actual) is match


def test_score_fields_counts_correct_wrong_missing_and_spurious():
    schema = {"a": {"name": "Atlas", "public": False, "dark": True, "extra": True}, "b": {"tags": []}}
    expected = {"a.name": "Atlas", "a.public": True, "b.tags": ["x"]}

    score = score_fields(expected, schema, all_leaf_fields(schema))

    assert (score.expected, score.filled, score.correct) == (3, 2, 1)
    assert score.missing == ["b.tags"]
    assert score.wrong == ["a.public: expected True, got False"]
    assert score.spurious == ["a.dark", "a.extra"]
    assert score.precision == 0.5


def test_score_checklist_checks_keywords_and_priority():
    checklist = "[HIGH PRIORITY]\n- Verify Stripe checkout\n[LOW PRIORITY]\n- Check search results\n"
    expected = [
        {"priority": "HIGH", "any_of": ["payment", "checkout"]},
        {"priority": "MEDIUM", "any_of": ["search"]},
        {"priority": "LOW", "any_of": ["email"]},
    ]

    score = score_checklist(expected, checklist)

    assert (score.covered, score.at_priority, score.items) == (2, 1, 2)
    assert score.missing == ["email"]


def test_simulated_answer_uses_facts_and_default():
    case = {"facts": {"a": {"answer": "It's Atlas."}}, "default_answer": "No."}

    assert simulated_answer(case, ["a", "b", "c"]) == "It's Atlas. No."


def test_run_case_drives_an_interview_to_a_checklist(schema_dir):
    class ForceOnlyIntent:
        def wants_checklist(self, user_input: str) -> bool:
            return user_input == FORCE_MESSAGE

    harness = build_harness(schema_dir, updates={"context.app_name": "Atlas"})
    harness.orchestrator.intent_detector = ForceOnlyIntent()
    case = {
        "id": "stub",
        "expected_app_type": "web",
        "description": "A web CRM",
        "max_turns": 2,
        "facts": {"context.app_name": {"answer": "Atlas.", "value": "Atlas"}},
        "expected_checklist": [{"priority": "HIGH", "any_of": ["test it"]}],
    }

    result = run_case(harness.orchestrator, case)

    assert result.error is None
    assert result.routed_correctly
    assert result.forced is True
    assert result.turns == 3
    assert result.transcript[2].content == "No."
    assert result.fields.correct == 1
    assert result.checklist.coverage == 1.0
    assert result.transcript[0].content == "A web CRM"


@pytest.mark.parametrize("path", sorted(CASES_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_case_files_are_well_formed(path):
    case = json.loads(path.read_text())

    assert case["id"] == path.stem
    assert case["expected_app_type"] in {"web", "mobile", "desktop", "api", "other"}
    assert case["description"]
    assert case["expected_checklist"]
    for item in case["expected_checklist"]:
        assert item["priority"] in {"HIGH", "MEDIUM", "LOW"}
        assert item["any_of"]
