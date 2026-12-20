"""Summary and Markdown report of the Foundry evaluations of one case set.

The report follows the reference agents: one table per Foundry run listing every case of the
dataset against the evaluators of that run, with a symbol and score per cell (passed, failed,
known failure, skipped by the judge, excluded for the case, no result), the verdicts excused
by a known failure and a link per run for the judges' reasons. It carries statuses, scores and
configured reasons only, never model answers, judge reasons or tool payloads.
"""

from __future__ import annotations

from typing import Any

from banking_evals.foundry.config import CaseSet

SYMBOLS = {"passed": "✅", "failed": "❌", "known_failure": "⚠️", "skipped": "⏭️", "errored": "—", "excluded": "⊘"}
Result = tuple[bool | None, float | None, bool]
COLLAPSE_AFTER = 8


def _merge(first: bool | None, second: bool | None) -> bool | None:
    """False beats an errored (None) result, which beats a pass."""
    if False in (first, second):
        return False
    return None if None in (first, second) else True


def _result_field(result: Any, name: str) -> Any:
    return result.get(name) if isinstance(result, dict) else getattr(result, name, None)


def collect_results(output_items: list[Any]) -> dict[str, dict[str, Result]]:
    """Per evaluator and case: pass state, lowest score and whether the judge skipped it.

    A composite evaluator emits several results per name; the case is skipped only when all are.
    """
    results: dict[str, dict[str, Result]] = {}
    for item in output_items:
        case_id = (getattr(item, "datasource_item", None) or {}).get("case_id")
        for result in getattr(item, "results", None) or []:
            bucket = results.setdefault(_result_field(result, "name"), {})
            passed, score = _result_field(result, "passed"), _result_field(result, "score")
            skipped = _result_field(result, "status") == "skipped"
            score = score if isinstance(score, int | float) else None
            if case_id in bucket:
                previous_passed, previous_score, previous_skipped = bucket[case_id]
                scores = [value for value in (previous_score, score) if value is not None]
                bucket[case_id] = (_merge(previous_passed, passed), min(scores) if scores else None,
                                   previous_skipped and skipped)
            else:
                bucket[case_id] = (passed, score, skipped)
    return results


def summarize(
    case_set_name: str, case_set: CaseSet, rows: list[dict[str, Any]], outcomes: list[dict[str, Any]],
) -> dict[str, Any]:
    known = {(item.case_id, item.evaluator): item.reason for item in case_set.known_failures}
    cases: dict[str, dict[str, dict[str, Any]]] = {row["case_id"]: {} for row in rows}
    for evaluator in case_set.evaluators:
        for row in rows:
            applies = case_set.applies(evaluator, row)
            cases[row["case_id"]][evaluator.id] = {"status": "errored" if applies else "excluded", "score": None}
    runs, excused = [], []
    for outcome in outcomes:
        runs.append({
            "eval_id": outcome["eval_id"], "run_id": outcome["run_id"], "status": outcome["status"],
            "report_url": outcome.get("report_url"), "evaluation": outcome.get("eval_name"),
            "evaluators": [evaluator.id for evaluator in outcome["evaluators"]],
            "case_ids": list(outcome["case_ids"]),
        })
        if outcome["status"] != "completed":
            continue
        for evaluator in outcome["evaluators"]:
            seen = outcome["results"].get(evaluator.id, {})
            for case_id in outcome["case_ids"]:
                passed, score, skipped = seen.get(case_id, (None, None, False))
                if skipped:
                    cases[case_id][evaluator.id] = {"status": "skipped", "score": None}
                    continue
                if passed is None:
                    continue
                failed = (case_id, evaluator.id) in known
                status = "passed" if passed else "known_failure" if failed else "failed"
                if status == "known_failure":
                    excused.append({"case_id": case_id, "evaluator": evaluator.id,
                                    "reason": known[(case_id, evaluator.id)]})
                cases[case_id][evaluator.id] = {
                    "status": status, "score": round(score, 2) if score is not None else None}
    evaluators = {}
    for evaluator in case_set.evaluators:
        statuses = [cases[row["case_id"]][evaluator.id]["status"] for row in rows]
        evaluators[evaluator.id] = {
            "blocking": evaluator.blocking, "rows": len(statuses) - statuses.count("excluded"),
            "excluded": statuses.count("excluded"), "passed": statuses.count("passed"),
            "failed": statuses.count("failed"), "known_failures": statuses.count("known_failure"),
            "skipped": statuses.count("skipped"), "errored": statuses.count("errored"),
        }
    complete = bool(runs) and all(run["status"] == "completed" for run in runs)
    status = "completed" if complete and not any(item["errored"] for item in evaluators.values()) else "incomplete"
    return {
        "schema_version": "1", "case_set": case_set_name, "status": status, "foundry_submission": "submitted",
        "runs": runs, "evaluators": evaluators, "cases": cases, "known_failures": excused,
    }


def _cell(cell: dict[str, Any]) -> str:
    symbol = SYMBOLS[cell["status"]]
    return f"{symbol} {cell['score']:g}" if cell["status"] in {"passed", "failed", "known_failure"} \
        and cell["score"] is not None else symbol


def _render_run(number: int, run: dict[str, Any], cases: dict[str, dict[str, dict[str, Any]]]) -> list[str]:
    link = f"[Open the run in Foundry]({run['report_url'].replace(')', '%29')})" if run.get("report_url") else ""
    state = "" if run["status"] == "completed" else f"run {run['status']}"
    lines = [f"#### Run {number}: `{run.get('evaluation') or run['run_id']}`", "",
             " · ".join(part for part in (link, state) if part) or "No portal link.", ""]
    names = run["evaluators"]
    collapse = len(cases) > COLLAPSE_AFTER
    if collapse:
        lines += [f"<details><summary>Results per case ({len(cases)} cases)</summary>", ""]
    lines += ["| Case | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
    lines += [f"| {case_id} | " + " | ".join(_cell(cells[name]) for name in names) + " |"
              for case_id, cells in cases.items()]
    return lines + (["", "</details>", ""] if collapse else [""])


def render_markdown(summary: dict[str, Any]) -> str:
    """The PR comment and job summary section for one case set: one table per Foundry run.

    Every table lists all the cases of the dataset against the evaluators of that run, so a
    case a run did not judge shows as excluded instead of disappearing.
    """
    cases: dict[str, dict[str, dict[str, Any]]] = summary.get("cases") or {}
    lines = [f"**Dataset `{summary['case_set']}`**: {summary['status']} (report-only, not a gate)", ""]
    statuses = [cell["status"] for case in cases.values() for cell in case.values()]
    if statuses:
        lines += [f"{len(cases)} cases: {statuses.count('passed')} ✅ passed, {statuses.count('failed')} ❌ failed, "
                  f"{statuses.count('known_failure')} ⚠️ excused, {statuses.count('skipped')} ⏭️ skipped, "
                  f"{statuses.count('excluded')} ⊘ excluded, {statuses.count('errored')} without result.", ""]
    for number, run in enumerate(summary.get("runs", []), start=1):
        lines += _render_run(number, run, cases)
    if statuses:
        lines += ["✅ meets the pass rule, ❌ misses it, ⚠️ misses it as a known failure, ⏭️ the judge skipped the case, "
                  "⊘ the evaluator is excluded for this case, — the judge returned no result.", ""]
    if summary.get("known_failures"):
        lines += [f"<details><summary>Excused by a known failure ({len(summary['known_failures'])})</summary>", ""]
        lines += [f"- `{item['case_id']}` / {item['evaluator']}: {item['reason']}" for item in summary["known_failures"]]
        lines += ["", "</details>", ""]
    if summary.get("incomplete_cases"):
        lines += [f"Not judged (no completed answer): {', '.join(summary['incomplete_cases'])}", ""]
    return "\n".join(lines)
