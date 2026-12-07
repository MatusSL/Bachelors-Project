from __future__ import annotations

import argparse
import json
import os
import statistics
from datetime import datetime
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent


def load_cases(pattern: str) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((EVALS_DIR / "cases").glob(pattern))]


def pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def render_report(results, models: str) -> str:
    scored = [r for r in results if r.error is None]
    field_scores = [r.fields for r in scored if r.fields and r.fields.expected]
    checklist_scores = [r.checklist for r in scored if r.checklist and r.checklist.expected]

    def mean(values):
        return statistics.mean(values) if values else 0.0

    lines = [
        f"# Evaluation results — {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"Models: {models}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Cases | {len(results)} ({len(results) - len(scored)} errored) |",
        f"| Router accuracy | {pct(mean([r.routed_correctly for r in results]))} |",
        f"| Field extraction precision | {pct(mean([s.precision for s in field_scores]))} |",
        f"| Field extraction recall | {pct(mean([s.recall for s in field_scores]))} |",
        f"| Fields set to true without being told (per case) | {mean([len(r.fields.spurious) for r in scored]):.1f} |",
        f"| Checklist coverage of expected items | {pct(mean([s.coverage for s in checklist_scores]))} |",
        f"| Expected items at the right priority or higher | {pct(mean([s.priority_accuracy for s in checklist_scores]))} |",
        f"| Average turns per interview | {mean([r.turns for r in scored]):.1f} |",
        f"| Interviews that ended without a checklist | {sum(r.checklist.items == 0 for r in scored)} |",
        f"| Interviews that hit the turn limit | {sum(r.forced for r in scored)} |",
        f"| Average seconds per case | {mean([r.seconds for r in results]):.0f} |",
        "",
        "## Per case",
        "",
        "| Case | Routed | Precision | Recall | Spurious | Coverage | Turns | Notes |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for r in results:
        if r.error:
            lines.append(f"| {r.case_id} | {r.app_type} | – | – | – | – | {r.turns} | error: {r.error} |")
            continue
        notes = []
        if r.checklist.items == 0:
            notes.append("no checklist produced")
        if r.fields.wrong:
            notes.append("wrong: " + "; ".join(r.fields.wrong))
        if r.checklist.missing:
            notes.append("checklist missing: " + "; ".join(r.checklist.missing))
        routed = r.app_type if r.routed_correctly else f"**{r.app_type}** (expected {r.expected_app_type})"
        precision = pct(r.fields.precision) if r.fields.expected else "–"
        recall = pct(r.fields.recall) if r.fields.expected else "–"
        lines.append(
            f"| {r.case_id} | {routed} | {precision} | {recall} | {len(r.fields.spurious)} "
            f"| {pct(r.checklist.coverage)} | {r.turns}{' (forced)' if r.forced else ''} | {' / '.join(notes)} |"
        )

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the checklist chatbot against the evaluation cases.")
    parser.add_argument("--cases", default="*.json", help="glob of case files inside evals/cases")
    parser.add_argument("--out", type=Path, default=EVALS_DIR / "results")
    args = parser.parse_args()

    os.environ.setdefault("DATABASE_URL", "sqlite://")
    os.environ.setdefault("JWT_SECRET", "evaluation-only-" + "x" * 32)

    from backend.config import get_settings
    from backend.core.build_orchestrator import build_orchestrator
    from evals.harness import run_case

    settings = get_settings()
    models = f"`{settings.llm_fast_model}` (fast), `{settings.llm_reasoning_model}` (reasoning) at {settings.llm_base_url}"
    orchestrator = build_orchestrator()

    results = []
    for case in load_cases(args.cases):
        print(f"Running {case['id']}...", flush=True)
        result = run_case(orchestrator, case)
        status = result.error or f"{result.turns} turns, recall {pct(result.fields.recall)}, coverage {pct(result.checklist.coverage)}"
        print(f"  {status}", flush=True)
        results.append(result)

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    report = args.out / f"{stamp}.md"
    report.write_text(render_report(results, models))

    transcripts = {
        r.case_id: [{"role": m.role, "content": m.content} for m in r.transcript] for r in results
    }
    (args.out / f"{stamp}-transcripts.json").write_text(json.dumps(transcripts, indent=2, ensure_ascii=False))

    print(f"\nReport written to {report}")


if __name__ == "__main__":
    main()
