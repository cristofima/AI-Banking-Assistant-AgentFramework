"""Calibration of the Foundry judges: known-bad answers must be scored low; always report-only.

Each entry of evals/calibration/low-scoring-answers.jsonl carries a synthetic query, the tool
calls the answer was given after, the defective answer and the evaluator that must fail it.
A judge that passes such an answer is not trustworthy enough to become blocking. Without
--submit this only validates the entries and exports their rows; submitting bills judge calls.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
from pathlib import Path
from typing import Any

from banking_evals.foundry import run as foundry_run
from banking_evals.foundry.config import CaseOverride, load_judges
from banking_evals.foundry.export import build_rows
from banking_evals.resources import repository_root

DEFAULT_ENTRIES = repository_root() / "evals" / "calibration" / "low-scoring-answers.jsonl"
SYMBOLS = {"low": "✅", "missed": "❌", "skipped": "⏭️", "no_result": "—"}


def load_entries(path: Path = DEFAULT_ENTRIES) -> list[dict[str, Any]]:
    root = repository_root().resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Calibration entries must be inside the repository checkout: {root}")
    entries = [json.loads(line) for line in resolved.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len({entry["id"] for entry in entries}) != len(entries):
        raise ValueError("Calibration entries need unique ids")
    return entries


def to_report(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """A replay-shaped report, so calibration rows go through the same export as real transcripts."""
    results = []
    for entry in entries:
        calls = [{"result": None, "error": None, **call, "turn": 0, "sequence": sequence}
                 for sequence, call in enumerate(entry["tool_calls"])]
        results.append({
            "case_id": entry["id"], "locale": entry["locale"], "tool_calls": calls,
            "turns": [{"turn": 0, "query": entry["query"], "final_answer": entry["answer"], "completed": True}],
        })
    return {"results": results}


def _verdict(summary: dict[str, Any], entry: dict[str, Any]) -> str:
    status = summary.get("cases", {}).get(entry["id"], {}).get(entry["evaluator"], {}).get("status")
    if status == "failed":
        return "low"
    return {"passed": "missed", "skipped": "skipped"}.get(status, "no_result")


def evaluate(
    entries: list[dict[str, Any]], submit: Callable[..., dict[str, Any]] | None = None, **options: Any,
) -> dict[str, Any]:
    """Judge every entry with its evaluator; `submit` defaults to the Foundry runner."""
    submit = submit or foundry_run.submit
    judges = load_judges()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        groups.setdefault((entry["case_set"], entry["evaluator"]), []).append(entry)
    outcomes = []
    for (case_set_name, evaluator_id), group in groups.items():
        case_set = judges.case_sets[case_set_name]
        evaluator = next(item for item in case_set.evaluators if item.id == evaluator_id)
        subset = case_set.model_copy(update={
            "evaluators": [evaluator], "known_failures": [],
            "cases": {entry["id"]: CaseOverride(add=[evaluator_id]) for entry in group},
        })
        rows = build_rows(to_report(group))
        summary = submit(f"{case_set_name}_calibration", subset, rows, **options)
        outcomes += [{"id": entry["id"], "case_set": case_set_name, "evaluator": evaluator_id,
                      "defect": entry["defect"], "result": _verdict(summary, entry)} for entry in group]
    complete = all(item["result"] != "no_result" for item in outcomes)
    return {"schema_version": "1", "case_set": "calibration", "foundry_submission": "submitted",
            "status": "completed" if complete else "incomplete", "entries": outcomes}


def render_markdown(summary: dict[str, Any]) -> str:
    entries = summary.get("entries", [])
    lines = [f"**Calibration**: {summary['status']} (report-only, not a gate)", ""]
    if not entries:
        return "\n".join(lines)
    missed = sum(item["result"] == "missed" for item in entries)
    low = sum(item["result"] == "low" for item in entries)
    unjudged = len(entries) - low - missed
    lines += [f"{len(entries)} known-bad answers: {low} scored low ✅, {missed} passed ❌, {unjudged} without a verdict "
              "(a judge that passes a known-bad answer cannot become blocking).", ""]
    lines += ["| Entry | Evaluator | Result |", "| --- | --- | --- |"]
    lines += [f"| {item['id']} | {item['evaluator']} | {SYMBOLS[item['result']]} |" for item in entries]
    return "\n".join(lines + [""])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entries", type=Path, default=DEFAULT_ENTRIES)
    foundry_run.add_submit_arguments(parser)
    args = parser.parse_args(argv)
    entries = load_entries(args.entries)
    if args.submit:
        summary = evaluate(entries, **foundry_run.submit_options(args))
    else:
        summary = {"schema_version": "1", "case_set": "calibration", "status": "not_submitted",
                   "foundry_submission": "not_submitted", "rows": len(build_rows(to_report(entries)))}
    foundry_run.write_outputs(args, summary, render_markdown(summary))
    missed = any(item["result"] == "missed" for item in summary.get("entries", []))
    return 0 if summary["status"] in {"completed", "not_submitted"} and not missed else 1


if __name__ == "__main__":
    raise SystemExit(main())
