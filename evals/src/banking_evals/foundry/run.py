"""Opt-in Foundry cloud evaluation of saved replay evidence; always report-only.

Without --submit this only validates configuration and exports rows. Submitting creates
remote evaluations and bills judge-model calls, so it needs explicit authorization.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from banking_evals.foundry.config import (
    CaseSet, JudgeEvaluator, RubricDefinition, load_judges, load_rubric,
)
from banking_evals.foundry.export import build_rows, split_complete, write_jsonl
from banking_evals.foundry.mapping import data_mapping, item_for, item_schema, uses_tool_definitions

AGENT_NAME = "home-banking-agent"
TERMINAL = {"completed", "failed", "canceled"}
AGENT_MODEL_VARIABLES = (
    "MODEL_DEPLOYMENT_NAME", "TRIAGE_MODEL_DEPLOYMENT_NAME",
    "ACCOUNT_MODEL_DEPLOYMENT_NAME", "TRANSACTION_MODEL_DEPLOYMENT_NAME",
)


def plan_runs(
    case_set: CaseSet, rows: list[dict[str, Any]],
) -> list[tuple[list[JudgeEvaluator], list[dict[str, Any]], bool]]:
    """Group evaluators that judge the same rows with the same item shape, one remote run per group."""
    groups: dict[tuple[tuple[str, ...], bool], tuple[list[JudgeEvaluator], list[dict[str, Any]], bool]] = {}
    for evaluator in case_set.evaluators:
        applicable = [row for row in rows if case_set.applies(evaluator, row)]
        if not applicable:
            continue
        with_tools = uses_tool_definitions(evaluator)
        key = (tuple(row["case_id"] for row in applicable), with_tools)
        groups.setdefault(key, ([], applicable, with_tools))[0].append(evaluator)
    return list(groups.values())


def testing_criterion(evaluator: JudgeEvaluator, deployment: str, rubric_version: str | None) -> dict[str, Any]:
    criterion: dict[str, Any] = {
        "type": "azure_ai_evaluator",
        "name": evaluator.id,
        "evaluator_name": evaluator.builtin or evaluator.rubric,
        "initialization_parameters": {"deployment_name": deployment},
        "data_mapping": data_mapping(evaluator),
    }
    if rubric_version is not None:
        criterion["evaluator_version"] = rubric_version
    return criterion


def evaluation_name(
    case_set_name: str, criteria: list[dict[str, Any]], judge: str, with_tools: bool, *, day: str | None = None,
) -> str:
    """`<agent>__<case set>__<UTC day>__<judge>__cfg-<hash>`: one Foundry evaluation per day and configuration.

    The hash covers the testing criteria (including rubric versions) and the item schema, so a
    changed mapping, threshold or rubric starts a new evaluation while compatible runs group
    under one for the portal's run comparison.
    """
    signature = hashlib.sha256(json.dumps(
        {"criteria": criteria, "item_schema": item_schema(with_tools)}, sort_keys=True).encode()).hexdigest()[:8]
    day = day or datetime.now(UTC).strftime("%Y-%m-%d")
    return f"{AGENT_NAME}__{case_set_name}__{day}__{judge}__cfg-{signature}"


def run_name(case_set_name: str, judge: str, environ: dict[str, str] | None = None) -> str:
    """`<case set>-<ci|local>-<judge>-<UTC timestamp>[-<revision>]`."""
    environ = os.environ if environ is None else environ
    origin = "ci" if environ.get("GITHUB_ACTIONS") == "true" else "local"
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    revision = environ.get("GITHUB_SHA", "")[:7]
    return "-".join(part for part in (case_set_name, origin, judge, stamp, revision) if part)


def resolve_evaluation(openai_client: Any, name: str, criteria: list[dict[str, Any]], with_tools: bool) -> str:
    """Reuse the evaluation called `name`; create it only when it does not exist yet."""
    for existing in openai_client.evals.list(order="desc"):
        if existing.name == name:
            return str(existing.id)
    return str(openai_client.evals.create(
        name=name, data_source_config={"type": "custom", "item_schema": item_schema(with_tools)},
        testing_criteria=criteria,
    ).id)


def ensure_rubric_version(project: Any, name: str, rubric: RubricDefinition) -> str:
    """Reuse the newest version with an identical definition; publish only when it changed."""
    wanted = rubric.model_dump(mode="json", exclude_none=True)
    for existing in project.beta.evaluators.list_versions(name=name):
        stored = existing.definition.as_dict()
        # The service adds generated wiring (prompt, schemas, metrics); only authored keys are compared.
        if {key: stored.get(key) for key in wanted} == wanted:
            return str(existing.version)
    created = project.beta.evaluators.create_version(
        name=name,
        evaluator_version={"name": name, "display_name": name, "categories": ["quality"], "definition": wanted},
    )
    return str(created.version)


def ensure_different_model(project: Any, judge: str, agents: list[str]) -> None:
    """A model must not grade its own answers: the judge differs from every agent deployment."""
    judge_model = project.deployments.get(judge).model_name
    for agent in agents:
        if judge_model == project.deployments.get(agent).model_name:
            raise SystemExit(f"Judge deployment {judge} serves the model of agent deployment {agent}; "
                             "use a different model")


def _wait(openai_client: Any, eval_id: str, run_id: str, timeout_seconds: float, poll_seconds: float) -> Any:
    deadline = time.monotonic() + timeout_seconds
    while True:
        run = openai_client.evals.runs.retrieve(run_id=run_id, eval_id=eval_id)
        if run.status in TERMINAL:
            return run
        if time.monotonic() >= deadline:
            openai_client.evals.runs.cancel(run_id=run_id, eval_id=eval_id)
            return run
        time.sleep(poll_seconds)


def summarize(
    case_set_name: str, case_set: CaseSet, rows: list[dict[str, Any]],
    outcomes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Controlled statuses and counts only; never answers, reasons or tool payloads."""
    known = {(item.case_id, item.evaluator) for item in case_set.known_failures}
    evaluators: dict[str, dict[str, Any]] = {}
    for evaluator in case_set.evaluators:
        applicable = {row["case_id"] for row in rows if case_set.applies(evaluator, row)}
        evaluators[evaluator.id] = {
            "blocking": evaluator.blocking, "rows": len(applicable),
            "excluded": len(rows) - len(applicable),
            "passed": 0, "failed": 0, "known_failures": 0, "errored": 0,
        }
    runs = []
    for outcome in outcomes:
        runs.append({"eval_id": outcome["eval_id"], "run_id": outcome["run_id"], "status": outcome["status"],
                     "report_url": outcome.get("report_url")})
        for evaluator in outcome["evaluators"]:
            counts = evaluators[evaluator.id]
            if outcome["status"] != "completed":
                counts["errored"] += len(outcome["case_ids"])
                continue
            seen = outcome["results"].get(evaluator.id, {})
            for case_id in outcome["case_ids"]:
                passed = seen.get(case_id)
                if passed is None:
                    counts["errored"] += 1
                elif passed:
                    counts["passed"] += 1
                elif (case_id, evaluator.id) in known:
                    counts["known_failures"] += 1
                else:
                    counts["failed"] += 1
    complete = bool(runs) and all(run["status"] == "completed" for run in runs)
    status = "completed" if complete and not any(c["errored"] for c in evaluators.values()) else "incomplete"
    return {
        "schema_version": "1", "case_set": case_set_name, "status": status,
        "foundry_submission": "submitted", "runs": runs, "evaluators": evaluators,
    }


def render_markdown(summary: dict[str, Any]) -> str:
    """The PR comment and job summary section; counts, statuses and Foundry links only."""
    lines = [f"Status: **{summary['status']}** (report-only, not a gate)", ""]
    evaluators = summary.get("evaluators") or {}
    if evaluators:
        lines += ["| Evaluator | Passed | Failed | Known failures | Errored | Excluded |",
                  "| --- | --- | --- | --- | --- | --- |"]
        lines += [f"| {name} | {c['passed']} | {c['failed']} | {c['known_failures']} | {c['errored']} "
                  f"| {c['excluded']} |" for name, c in evaluators.items()]
        lines.append("")
    links = [f"[Run {number} in Foundry]({run['report_url'].replace(')', '%29')})"
             for number, run in enumerate(summary.get("runs", []), start=1) if run.get("report_url")]
    if links:
        lines += [" · ".join(links), ""]
    if summary.get("incomplete_cases"):
        lines += [f"Not judged (no completed answer): {', '.join(summary['incomplete_cases'])}", ""]
    return "\n".join(lines)


def collect_results(output_items: list[Any]) -> dict[str, dict[str, bool | None]]:
    """Composite evaluators emit several results under one name; a case passes only if all do."""
    results: dict[str, dict[str, bool | None]] = {}
    for item in output_items:
        datasource_item = getattr(item, "datasource_item", None) or {}
        case_id = datasource_item.get("case_id")
        for result in getattr(item, "results", None) or []:
            name = result["name"] if isinstance(result, dict) else result.name
            passed = result.get("passed") if isinstance(result, dict) else result.passed
            bucket = results.setdefault(name, {})
            # False beats an errored (None) result, which beats a pass.
            bucket[case_id] = False if False in (bucket.get(case_id), passed) else (
                None if None in (bucket.get(case_id, True), passed) else True)
    return results


def submit(
    case_set_name: str, case_set: CaseSet, rows: list[dict[str, Any]], *,
    endpoint: str, deployment: str, agent_deployments: list[str],
    timeout_seconds: float = 900, poll_seconds: float = 5,
) -> dict[str, Any]:
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    outcomes = []
    with DefaultAzureCredential() as credential, AIProjectClient(endpoint=endpoint, credential=credential) as project:
        ensure_different_model(project, deployment, agent_deployments)
        openai_client = project.get_openai_client()
        versions: dict[str, str] = {}
        for evaluators, group_rows, with_tools in plan_runs(case_set, rows):
            criteria = []
            for evaluator in evaluators:
                if evaluator.rubric and evaluator.rubric not in versions:
                    versions[evaluator.rubric] = ensure_rubric_version(
                        project, evaluator.rubric, load_rubric(evaluator.rubric))
                criteria.append(testing_criterion(
                    evaluator, deployment, versions.get(evaluator.rubric) if evaluator.rubric else None,
                ))
            eval_id = resolve_evaluation(
                openai_client, evaluation_name(case_set_name, criteria, deployment, with_tools),
                criteria, with_tools)
            run = openai_client.evals.runs.create(
                eval_id=eval_id, name=run_name(case_set_name, deployment),
                metadata={key: value for key, value in {
                    "judge_deployment": deployment, "workflow_run": os.getenv("GITHUB_RUN_ID", ""),
                }.items() if value},
                data_source={"type": "jsonl", "source": {
                    "type": "file_content",
                    "content": [{"item": item_for(row, with_tools)} for row in group_rows],
                }},
            )
            finished = _wait(openai_client, eval_id, run.id, timeout_seconds, poll_seconds)
            results: dict[str, dict[str, bool | None]] = {}
            if finished.status == "completed":
                results = collect_results(list(openai_client.evals.runs.output_items.list(
                    run_id=run.id, eval_id=eval_id,
                )))
            outcomes.append({
                "eval_id": eval_id, "run_id": run.id, "status": finished.status,
                "report_url": getattr(finished, "report_url", None),
                "evaluators": evaluators, "case_ids": [row["case_id"] for row in group_rows],
                "results": results,
            })
    return summarize(case_set_name, case_set, rows, outcomes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-set", required=True)
    parser.add_argument("--report", type=Path, required=True, help="Saved replay report JSON")
    parser.add_argument("--rows-output", type=Path, help="Write Foundry-shaped JSONL rows (new file)")
    parser.add_argument("--output", type=Path, required=True, help="Write the controlled summary (new file)")
    parser.add_argument("--markdown-output", type=Path, help="Write the PR comment section (new file)")
    parser.add_argument("--submit", action="store_true", help="Create remote evaluations (billable)")
    parser.add_argument("--project-endpoint", default=os.getenv("FOUNDRY_PROJECT_ENDPOINT"))
    parser.add_argument("--judge-model", default=os.getenv("JUDGE_MODEL_DEPLOYMENT_NAME"))
    parser.add_argument("--agent-model", action="append", dest="agent_models",
                        help="Agent deployment the judge must differ from; repeatable. Defaults to the "
                             "MODEL, TRIAGE_MODEL, ACCOUNT_MODEL and TRANSACTION_MODEL deployment variables")
    args = parser.parse_args(argv)
    agent_models = sorted(set(args.agent_models or [
        os.environ[name] for name in AGENT_MODEL_VARIABLES if os.getenv(name)]))

    case_set = load_judges().case_sets[args.case_set]
    if case_set.report == "azd":
        raise SystemExit("This case set has no saved replay transcript for this runner to export")
    complete, incomplete = split_complete(json.loads(args.report.read_text(encoding="utf-8")))
    rows = build_rows(complete)
    if args.rows_output:
        write_jsonl(rows, args.rows_output)
    if not args.submit:
        summary = {"schema_version": "1", "case_set": args.case_set, "status": "not_submitted",
                   "foundry_submission": "not_submitted", "rows": len(rows)}
    else:
        if not (args.project_endpoint and args.judge_model and agent_models):
            raise SystemExit("--submit needs FOUNDRY_PROJECT_ENDPOINT, JUDGE_MODEL_DEPLOYMENT_NAME "
                             "and at least one agent deployment")
        summary = submit(args.case_set, case_set, rows, endpoint=args.project_endpoint,
                         deployment=args.judge_model, agent_deployments=agent_models)
    summary["incomplete_cases"] = incomplete
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    if args.markdown_output:
        with args.markdown_output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(render_markdown(summary))
    return 0 if summary["status"] in {"completed", "not_submitted"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
