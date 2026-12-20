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
import os
from pathlib import Path
from typing import Any

from banking_evals.foundry import run as foundry_run
from banking_evals.foundry.config import load_judges
from banking_evals.foundry.export import build_rows
from banking_evals.resources import repository_root

DEFAULT_ENTRIES = repository_root() / "evals" / "calibration" / "low-scoring-answers.jsonl"
SYMBOLS = {"low": "✅", "missed": "❌", "skipped": "⏭️", "no_result": "—"}


def load_entries(path: Path = DEFAULT_ENTRIES) -> list[dict[str, Any]]:
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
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
        subset = case_set.model_copy(update={"evaluators": [evaluator], "cases": {}, "known_failures": []})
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
    parser.add_argument("--output", type=Path, required=True, help="Write the controlled summary (new file)")
    parser.add_argument("--markdown-output", type=Path, help="Write the PR comment section (new file)")
    parser.add_argument("--submit", action="store_true", help="Create remote evaluations (billable)")
    parser.add_argument("--project-endpoint", default=os.getenv("FOUNDRY_PROJECT_ENDPOINT"))
    parser.add_argument("--judge-model", default=os.getenv("JUDGE_MODEL_DEPLOYMENT_NAME"))
    parser.add_argument("--agent-model", action="append", dest="agent_models",
                        help="Agent deployment the judge must differ from; repeatable")
    args = parser.parse_args(argv)
    entries = load_entries(args.entries)
    if not args.submit:
        rows = sum(len(build_rows(to_report([entry]))) for entry in entries)
        summary = {"schema_version": "1", "case_set": "calibration", "status": "not_submitted",
                   "foundry_submission": "not_submitted", "rows": rows}
    else:
        agent_models = sorted(set(args.agent_models or [
            os.environ[name] for name in foundry_run.AGENT_MODEL_VARIABLES if os.getenv(name)]))
        if not (args.project_endpoint and args.judge_model and agent_models):
            raise SystemExit("--submit needs FOUNDRY_PROJECT_ENDPOINT, JUDGE_MODEL_DEPLOYMENT_NAME "
                             "and at least one agent deployment")
        summary = evaluate(entries, endpoint=args.project_endpoint, deployment=args.judge_model,
                           agent_deployments=agent_models)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    if args.markdown_output:
        with args.markdown_output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(render_markdown(summary))
    missed = any(item["result"] == "missed" for item in summary.get("entries", []))
    return 0 if summary["status"] in {"completed", "not_submitted"} and not missed else 1


if __name__ == "__main__":
    raise SystemExit(main())
