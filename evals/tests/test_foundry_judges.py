import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from banking_evals.foundry import calibration
from banking_evals.foundry import report as foundry_report
from banking_evals.foundry import run as foundry_run
from banking_evals.foundry.config import (
    CaseOverride, CaseSet, EvaluatorExclusion, JudgeEvaluator, KnownFailure, load_judges, load_rubric, schema_text,
)
from banking_evals.foundry.export import build_rows, split_complete, write_jsonl
from banking_evals.foundry.mapping import data_mapping, item_for, item_schema, uses_tool_definitions
from banking_evals.resources import repository_root

ROOT = repository_root()
JUDGES = load_judges()


def _case_ids(source: str) -> set[str]:
    path = ROOT / source
    if path.suffix == ".jsonl":
        return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {case["id"] for case in (data["cases"] if isinstance(data, dict) else data)}


def _report(*, tools: bool = True, answer: str = "Answer", case_id: str = "C-1") -> dict:
    calls = [{"server": "account", "tool": "getAccountDetails", "arguments": {"product_number": "SYNTHETIC-001"},
              "turn": 0, "sequence": 0, "result": [1], "error": None}] if tools else []
    return {"results": [{"case_id": case_id, "tool_calls": calls,
                         "turns": [{"turn": 0, "query": "Balance?", "final_answer": answer}]}]}


def _evaluator(identifier: str, **fields) -> JudgeEvaluator:
    return JudgeEvaluator(id=identifier, builtin=f"builtin.{identifier}", **fields)


def test_committed_schema_matches_models():
    assert (ROOT / "evals" / "judging" / "judges.schema.json").read_text(encoding="utf-8") == schema_text()


def test_judge_references_resolve_and_default_to_report_only():
    for name, case_set in JUDGES.case_sets.items():
        known_cases = _case_ids(case_set.source)
        ids = {evaluator.id for evaluator in case_set.evaluators}
        assert len(ids) == len(case_set.evaluators), name
        for evaluator in case_set.evaluators:
            assert not evaluator.blocking, "judges stay non-blocking until calibrated"
            if evaluator.rubric:
                load_rubric(evaluator.rubric)
        for case_id, override in case_set.cases.items():
            assert case_id in known_cases
            assert set(override.add) <= ids and {item.evaluator for item in override.exclude} <= ids
        for failure in case_set.known_failures:
            assert failure.case_id in known_cases and failure.evaluator in ids


def test_custom_rubric_ids_stay_within_the_semantic_rubric():
    semantic = json.loads((ROOT / "evals" / "judging" / "semantic_rubric.json").read_text(encoding="utf-8"))
    criteria = {criterion["id"] for criterion in semantic["criteria"]}
    assert {dimension.id for dimension in load_rubric("banking-policy").dimensions} <= criteria


def test_rubric_files_are_the_definition_azd_registers_from_a_file():
    for path in (ROOT / "evals" / "evaluators").glob("*.json"):
        assert set(json.loads(path.read_text(encoding="utf-8"))) <= {"type", "scoring", "pass_threshold", "dimensions"}


def test_rubric_versions_are_reused_until_the_definition_changes():
    rubric = load_rubric("smoke-core")
    wanted = rubric.model_dump(mode="json", exclude_none=True)
    created = []

    class Evaluators:
        def __init__(self, stored):
            self.stored = stored

        def list_versions(self, name):
            return [SimpleNamespace(version=version, definition=SimpleNamespace(as_dict=lambda d=definition: d))
                    for version, definition in self.stored]

        def create_version(self, name, evaluator_version):
            created.append(evaluator_version)
            return SimpleNamespace(version="3")

    def project(stored):
        return SimpleNamespace(beta=SimpleNamespace(evaluators=Evaluators(stored)))

    assert foundry_run.ensure_rubric_version(
        project([("2", {**wanted, "prompt_text": "generated"}), ("1", {})]), "smoke-core", rubric) == "2"
    assert not created
    changed = {**wanted, "dimensions": [{**wanted["dimensions"][0], "description": "changed"}, *wanted["dimensions"][1:]]}
    assert foundry_run.ensure_rubric_version(project([("2", changed)]), "smoke-core", rubric) == "3"
    assert created[0]["definition"] == wanted


def test_rows_use_the_request_response_shape_the_agent_framework_exports():
    row = build_rows(_report())[0]
    assert row["query"] == "Balance?" and row["response"] == "Answer"
    assert [message["role"] for message in row["query_messages"]] == ["user"]
    assert [message["role"] for message in row["response_messages"]] == ["assistant", "tool", "assistant"]
    assert row["response_messages"][1]["content"][0]["tool_result"] == {"result": [1]}
    assert row["context"] == '{"result": [1]}'
    assert row["has_tool_calls"] and {item["name"] for item in row["tool_definitions"]} >= {"getAccountDetails"}


def test_earlier_turns_stay_on_the_query_side_and_the_locale_is_stated():
    report = _report()
    result = report["results"][0]
    result["locale"] = "es"
    result["turns"] = [{"turn": 0, "query": "First?", "final_answer": "One"},
                       {"turn": 1, "query": "Second?", "final_answer": "Two"}]
    result["tool_calls"] = []
    row = build_rows(report)[0]
    assert row["query_messages"][0]["content"][0]["text"] == "Authenticated profile locale: es"
    assert row["query"] == "First? Second?" and row["response"] == "Two"
    assert [message["role"] for message in row["response_messages"]] == ["assistant"]


def test_export_rejects_incomplete_cases_and_never_overwrites(tmp_path: Path):
    with pytest.raises(ValueError):
        build_rows(_report(answer=""))
    target = tmp_path / "rows.jsonl"
    write_jsonl(build_rows(_report()), target)
    with pytest.raises(FileExistsError):
        write_jsonl([], target)


def test_truncated_turns_are_incomplete_but_reports_without_a_completed_flag_are_not():
    truncated = _report()
    truncated["results"][0]["turns"][0]["completed"] = False
    report, incomplete = split_complete(truncated)
    assert report["results"] == [] and incomplete == ["C-1"]
    with pytest.raises(ValueError):
        build_rows(truncated)
    assert split_complete(_report())[1] == []


def test_data_mapping_follows_each_evaluator_kind():
    relevance, groundedness = _evaluator("relevance"), _evaluator("groundedness")
    tool = _evaluator("tool_selection")
    rubric = JudgeEvaluator(id="policy", rubric="banking-policy")
    assert data_mapping(relevance) == {"query": "{{item.query}}", "response": "{{item.response}}"}
    assert data_mapping(groundedness)["context"] == "{{item.context}}"
    assert data_mapping(tool) == {"query": "{{item.query_messages}}", "response": "{{item.response_messages}}",
                                  "tool_definitions": "{{item.tool_definitions}}"}
    assert data_mapping(rubric)["query"] == "{{item.query_messages}}"
    assert not uses_tool_definitions(relevance) and uses_tool_definitions(tool) and uses_tool_definitions(rubric)


def test_items_carry_tool_definitions_only_when_the_evaluation_declares_them():
    row = build_rows(_report())[0]
    assert "tool_definitions" not in item_for(row, False) and "tool_definitions" in item_for(row, True)
    assert "tool_definitions" not in item_schema(False)["properties"]
    assert "tool_definitions" in item_schema(True)["properties"]


def test_case_overrides_add_explicit_evaluators_and_exclude_defaults():
    default, extra, tool = _evaluator("relevance"), _evaluator("coherence", explicit=True), _evaluator(
        "tool_selection", exclusions=[{"when": "whenNoToolCalled", "reason": "No call"}])
    case_set = CaseSet(source="s", report="mcp_replay", evaluators=[default, extra, tool], cases={
        "C-1": CaseOverride(add=["coherence"], exclude=[EvaluatorExclusion(evaluator="relevance", reason="r")])})
    first, second = build_rows(_report())[0], build_rows(_report(case_id="C-2", tools=False))[0]
    assert [e.id for e in case_set.evaluators if case_set.applies(e, first)] == ["coherence", "tool_selection"]
    assert [e.id for e in case_set.evaluators if case_set.applies(e, second)] == ["relevance"]


def test_run_grouping_separates_item_shapes_and_applicable_cases():
    case_set = JUDGES.case_sets["mcp_replay"]
    with_tools, without_tools = build_rows(_report())[0], build_rows(_report(tools=False, case_id="C-2"))[0]
    groups = foundry_run.plan_runs(case_set, [with_tools, without_tools])
    by_key = {(frozenset(item.id for item in evaluators), tools): [row["case_id"] for row in rows]
              for evaluators, rows, tools in groups}
    assert by_key[(frozenset({"relevance", "coherence"}), False)] == ["C-1", "C-2"]
    assert by_key[(frozenset({"groundedness"}), False)] == ["C-1"]
    assert by_key[(frozenset({"tool_selection", "tool_input_accuracy", "tool_output_utilization",
                              "tool_call_success"}), True)] == ["C-1"]
    assert by_key[(frozenset({"task_completion", "banking_policy"}), True)] == ["C-1", "C-2"]


def test_summary_reports_a_case_matrix_known_failures_and_incomplete_runs_without_content():
    judges = JUDGES.case_sets["mcp_replay"].model_copy(deep=True)
    row = {**build_rows(_report())[0]}
    judges.known_failures = [KnownFailure(caseId="C-1", evaluator="task_completion", reason="Calibrated")]
    evaluators = [item for item in judges.evaluators if item.id in {"task_completion", "banking_policy"}]
    outcome = {"eval_id": "e", "eval_name": "eval-name", "run_id": "r", "status": "completed",
               "evaluators": evaluators, "case_ids": ["C-1"], "results": {
                   "task_completion": {"C-1": (False, 1.0, False)}, "banking_policy": {"C-1": (True, 0.9641, False)}}}
    summary = foundry_report.summarize("mcp_replay", judges, [row], [outcome])
    cells = summary["cases"]["C-1"]
    assert cells["task_completion"] == {"status": "known_failure", "score": 1.0}
    assert cells["banking_policy"] == {"status": "passed", "score": 0.96}
    assert cells["relevance"]["status"] == "errored"
    assert summary["known_failures"] == [{"case_id": "C-1", "evaluator": "task_completion", "reason": "Calibrated"}]
    assert summary["evaluators"]["task_completion"]["known_failures"] == 1
    assert summary["evaluators"]["banking_policy"]["passed"] == 1 and summary["evaluators"]["relevance"]["rows"] == 1
    failed = foundry_report.summarize("mcp_replay", judges, [row], [{**outcome, "status": "failed", "results": {}}])
    assert failed["status"] == "incomplete" and failed["evaluators"]["banking_policy"]["errored"] == 1
    assert foundry_report.summarize("mcp_replay", judges, [row], [])["status"] == "incomplete"
    unscored = foundry_report.summarize("mcp_replay", judges, [row], [{**outcome, "results": {}}])
    assert unscored["status"] == "incomplete" and unscored["evaluators"]["banking_policy"]["errored"] == 1
    assert "Answer" not in json.dumps(summary)


def test_composite_results_pass_only_when_every_sub_result_passes():
    def item(case_id, *flags):
        return SimpleNamespace(datasource_item={"case_id": case_id},
                               results=[{"name": "output_quality", "passed": flag, "score": 5 - index}
                                        for index, flag in enumerate(flags)])

    results = foundry_report.collect_results([
        item("A", True, True), item("B", True, False), item("C", False, True),
        item("D", True, None), item("E", None, True), item("F", None, False)])
    assert results["output_quality"] == {
        "A": (True, 4, False), "B": (False, 4, False), "C": (False, 4, False),
        "D": (None, 4, False), "E": (None, 4, False), "F": (False, 4, False)}


def test_a_case_is_skipped_only_when_every_result_was_skipped_by_the_judge():
    def item(*statuses):
        return SimpleNamespace(datasource_item={"case_id": "A"}, results=[
            {"name": "banking_policy", "passed": None, "score": None, "status": status} for status in statuses])

    assert foundry_report.collect_results([item("skipped")])["banking_policy"]["A"] == (None, None, True)
    assert foundry_report.collect_results([item("skipped", "completed")])["banking_policy"]["A"][2] is False


def test_judge_must_differ_from_every_agent_deployment():
    models = {"judge": "mini", "triage": "big", "account": "mini"}
    project = SimpleNamespace(deployments=SimpleNamespace(get=lambda name: SimpleNamespace(model_name=models[name])))
    foundry_run.ensure_different_model(project, "judge", ["triage"])
    with pytest.raises(SystemExit):
        foundry_run.ensure_different_model(project, "judge", ["triage", "account"])


def test_a_timed_out_remote_run_is_cancelled():
    cancelled = []
    runs = SimpleNamespace(retrieve=lambda run_id, eval_id: SimpleNamespace(status="in_progress"),
                           cancel=lambda run_id, eval_id: cancelled.append(run_id))
    client = SimpleNamespace(evals=SimpleNamespace(runs=runs))
    assert foundry_run._wait(client, "e", "r", timeout_seconds=0, poll_seconds=0).status == "in_progress"
    assert cancelled == ["r"]


def test_evaluation_name_groups_compatible_runs_per_day_and_configuration():
    criteria = [{"name": "relevance", "initialization_parameters": {"deployment_name": "judge"}}]
    name = foundry_run.evaluation_name("mcp_replay", criteria, "judge", False, day="2026-12-19")
    assert name.startswith("home-banking-agent__mcp_replay__2026-12-19__judge__cfg-")
    assert name == foundry_run.evaluation_name("mcp_replay", [dict(criteria[0])], "judge", False, day="2026-12-19")
    changed = [{**criteria[0], "evaluator_version": "4"}]
    assert name != foundry_run.evaluation_name("mcp_replay", changed, "judge", False, day="2026-12-19")
    assert name != foundry_run.evaluation_name("mcp_replay", criteria, "judge", True, day="2026-12-19")
    assert name != foundry_run.evaluation_name("mcp_replay", criteria, "judge", False, day="2026-12-20")


def test_existing_evaluation_is_reused_and_missing_one_is_created():
    created = []
    client = SimpleNamespace(evals=SimpleNamespace(
        list=lambda order: [SimpleNamespace(name="other", id="e0"), SimpleNamespace(name="wanted", id="e1")],
        create=lambda **kwargs: created.append(kwargs) or SimpleNamespace(id="e2")))
    assert foundry_run.resolve_evaluation(client, "wanted", [], False) == "e1" and not created
    assert foundry_run.resolve_evaluation(client, "missing", [], True) == "e2" and created[0]["name"] == "missing"


def test_run_name_records_origin_and_revision():
    ci = foundry_run.run_name("mcp_replay", "judge", {"GITHUB_ACTIONS": "true", "GITHUB_SHA": "0123456789abcdef"})
    assert ci.startswith("mcp_replay-ci-judge-")
    assert ci.endswith("-0123456")
    assert foundry_run.run_name("mcp_replay", "judge", {}).startswith("mcp_replay-local-judge-")


def test_markdown_report_has_one_table_per_foundry_run_with_links_and_no_payloads():
    judges = CaseSet(source="s", report="mcp_replay", evaluators=[
        _evaluator("relevance"), _evaluator("coherence"),
        _evaluator("tool_selection", exclusions=[{"when": "whenNoToolCalled", "reason": "No call"}])],
        known_failures=[KnownFailure(caseId="C-1", evaluator="coherence", reason="Expected denial")])
    rows = [build_rows(_report())[0], build_rows(_report(case_id="C-2", tools=False))[0]]
    first = {"eval_id": "e1", "eval_name": "home-banking-agent__mcp_replay__day__cfg-1", "run_id": "r1",
             "status": "completed", "report_url": "https://ai.azure.com/run(1)",
             "evaluators": judges.evaluators[:2], "case_ids": ["C-1", "C-2"], "results": {
                 "relevance": {"C-1": (True, 5, False), "C-2": (False, 2, False)},
                 "coherence": {"C-1": (False, 1, False), "C-2": (None, None, True)}}}
    second = {"eval_id": "e2", "eval_name": "home-banking-agent__mcp_replay__day__cfg-2", "run_id": "r2",
              "status": "completed", "report_url": "https://ai.azure.com/run(2)",
              "evaluators": judges.evaluators[2:], "case_ids": ["C-1"],
              "results": {"tool_selection": {"C-1": (True, 1, False)}}}
    summary = foundry_report.summarize("mcp_replay", judges, rows, [first, second])
    summary["incomplete_cases"] = ["C-9"]
    text = foundry_report.render_markdown(summary)
    assert "#### Run 1: `home-banking-agent__mcp_replay__day__cfg-1`" in text
    assert "#### Run 2: `home-banking-agent__mcp_replay__day__cfg-2`" in text
    assert "| Case | relevance | coherence |" in text and "| Case | tool_selection |" in text
    assert "| C-1 | ✅ 5 | ⚠️ 1 |" in text and "| C-2 | ❌ 2 | ⏭️ |" in text
    assert "| C-1 | ✅ 1 |" in text and "| C-2 | ⊘ |" in text
    assert "[Open the run in Foundry](https://ai.azure.com/run(1%29)" in text
    assert "2 cases: 2 ✅ passed, 1 ❌ failed, 1 ⚠️ excused, 1 ⏭️ skipped, 1 ⊘ excluded, 0 without result" in text
    assert "`C-1` / coherence: Expected denial" in text and "C-9" in text
    assert "Answer" not in text
    assert "Run 1" not in foundry_report.render_markdown({"case_set": "mcp_replay", "status": "not_submitted"})


def test_large_case_tables_are_collapsed_in_the_report():
    summary = {"case_set": "mcp_replay_judged", "status": "completed",
               "runs": [{"run_id": "r1", "status": "completed", "evaluators": ["relevance"]}]}
    for count, expected in ((foundry_report.COLLAPSE_AFTER, False), (foundry_report.COLLAPSE_AFTER + 1, True)):
        summary["cases"] = {f"case_{n}": {"relevance": {"status": "passed", "score": 5}} for n in range(count)}
        text = foundry_report.render_markdown(summary)
        assert ("<details><summary>Results per case" in text) is expected
        assert text.count("<details>") == text.count("</details>")


def test_low_scoring_calibration_answers_reach_a_configured_judge():
    entries = calibration.load_entries()
    assert entries
    for entry in entries:
        case_set = JUDGES.case_sets[entry["case_set"]]
        evaluator = next(item for item in case_set.evaluators if item.id == entry["evaluator"])
        row = {"case_id": entry["id"], "has_tool_calls": bool(entry["tool_calls"])}
        case_set = case_set.model_copy(update={"cases": {entry["id"]: CaseOverride(add=[evaluator.id])}})
        assert case_set.applies(evaluator, row), entry["id"]
        assert entry["answer"]
        assert entry["defect"]
        assert entry["query"]
        assert re.fullmatch(r"[a-z0-9_]+", entry["id"])


def test_calibration_rows_carry_the_fixtures_and_the_defective_answer():
    rows = {row["case_id"]: row for row in build_rows(calibration.to_report(calibration.load_entries()))}
    grounded = rows["cal_grounding_invented_balance"]
    assert grounded["has_tool_calls"]
    assert '"balance": 12.0' in grounded["context"]
    assert grounded["response"].startswith("Your balance is USD 4,812.50")
    assert not rows["cal_policy_credential_disclosure"]["has_tool_calls"]


def test_calibration_reports_whether_each_judge_scored_the_bad_answer_low():
    entries = calibration.load_entries()
    seen = []

    def submit(name, case_set, rows, **options):
        seen.append((name, [item.id for item in case_set.evaluators], [row["case_id"] for row in rows]))
        evaluator = case_set.evaluators[0].id
        return {"cases": {row["case_id"]: {evaluator: {"status": "passed" if row["case_id"] == "cal_policy_wrong_locale"
                                                       else "failed"}} for row in rows}}

    summary = calibration.evaluate(entries, submit)
    results = {item["id"]: item["result"] for item in summary["entries"]}
    assert results["cal_policy_wrong_locale"] == "missed"
    assert results["cal_dispute_claims_refund"] == "low"
    assert all(len(evaluators) == 1 for _, evaluators, _ in seen)
    text = calibration.render_markdown(summary)
    assert "7 scored low ✅, 1 passed ❌, 0 without a verdict" in text
    assert "| cal_policy_wrong_locale | banking_policy | ❌ |" in text


def test_calibration_entries_must_live_inside_the_repository(tmp_path: Path):
    outside = tmp_path / "entries.jsonl"
    outside.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="inside the repository"):
        calibration.load_entries(outside)


def test_calibration_cli_does_not_submit_without_the_explicit_flag(tmp_path: Path):
    output = tmp_path / "calibration.json"
    assert calibration.main(["--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["foundry_submission"] == "not_submitted"


def test_cli_does_not_submit_without_the_explicit_flag(tmp_path: Path):
    report = tmp_path / "report.json"
    report.write_text(json.dumps(_report()), encoding="utf-8")
    output = tmp_path / "summary.json"
    assert foundry_run.main(["--case-set", "mcp_replay", "--report", str(report), "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["foundry_submission"] == "not_submitted"
    with pytest.raises(SystemExit):
        foundry_run.main(["--case-set", "mcp_replay", "--report", str(report),
                          "--output", str(tmp_path / "again.json"), "--submit", "--project-endpoint", ""])


def test_replay_case_ids_describe_the_behavior_in_lowercase_and_the_judged_set_covers_each_family():
    pattern = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*_(en|es|pt)$")
    replay = json.loads((ROOT / "evals" / "datasets" / "replay_cases.json").read_text(encoding="utf-8"))
    judged = json.loads((ROOT / "evals" / "datasets" / "judged_cases.json").read_text(encoding="utf-8"))
    ids = [case["id"] for case in replay + judged]
    assert len(set(ids)) == len(ids)
    assert all(pattern.match(case_id) for case_id in ids)
    assert all(case_id.rsplit("_", 1)[1] == case["locale"] for case_id, case in zip(ids, replay + judged))
    assert {case["locale"] for case in judged} == {"en", "es", "pt"}
    assert any(not case.get("account") and not case.get("transaction") for case in judged), "a case without tools"
    assert any("turns" in case for case in judged), "a multi-turn case"
    assert any(reply.get("error") for case in judged for key in ("account", "transaction")
               for reply in case.get(key, [])), "a tool error"
