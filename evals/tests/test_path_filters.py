"""Pins the Hosted Agent CI job routing declared in .github/path-filters/eval.yml."""

import re
from pathlib import Path

import pytest

from banking_evals.resources import repository_root

ROOT = repository_root()
FILTERS = ROOT / ".github" / "path-filters" / "eval.yml"
WORKFLOW = ROOT / ".github" / "workflows" / "ci-hosted-agent.yml"
JOBS = ("build_and_test", "dispute_offline", "semantic_offline", "replay_smoke")


def _parse_filters() -> dict[str, list[str]]:
    """Resolve the anchors of the small `name: [- 'glob' | - *alias]` subset used by the file."""
    groups: dict[str, list[tuple[str, str]]] = {}
    current: list[tuple[str, str]] | None = None
    for line in FILTERS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            current = groups.setdefault(line.split(":")[0].strip(), [])
        else:
            item = line.strip()[2:].strip()
            current.append(("alias", item[1:]) if item.startswith("*") else ("glob", item.strip("'")))

    def resolve(name: str) -> list[str]:
        return [g for kind, value in groups[name] for g in (resolve(value) if kind == "alias" else [value])]

    return {name: resolve(name) for name in groups}


def _glob_regex(pattern: str) -> re.Pattern[str]:
    out, index = "", 0
    while index < len(pattern):
        char = pattern[index]
        if pattern.startswith("**", index):
            out += ".*"
            index += 2
        elif char == "*":
            out += "[^/]*"
            index += 1
        elif char == "{":
            out += "(?:"
            index += 1
        elif char == "}":
            out += ")"
            index += 1
        elif char == ",":
            out += "|"
            index += 1
        else:
            out += re.escape(char)
            index += 1
    return re.compile(out + "$")


FILTER_GROUPS = _parse_filters()


def _jobs_for(path: str) -> set[str]:
    return {job for job in JOBS if any(_glob_regex(g).match(path) for g in FILTER_GROUPS[job])}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("evals/datasets/dispute_cases.json", {"dispute_offline"}),
        ("evals/datasets/semantic_cases.json", {"dispute_offline", "semantic_offline"}),
        ("evals/datasets/replay_cases.json", {"build_and_test", "dispute_offline", "replay_smoke"}),
        ("evals/datasets/judged_cases.json", {"dispute_offline", "replay_smoke"}),
        ("evals/judging/judges.json", {"dispute_offline", "replay_smoke"}),
        ("evals/src/banking_evals/scoring.py", set(JOBS)),
        ("evals/pyproject.toml", set(JOBS)),
        (".github/workflows/ci-hosted-agent.yml", set(JOBS)),
        (".github/path-filters/eval.yml", set(JOBS)),
    ],
)
def test_path_selects_expected_jobs(path: str, expected: set[str]) -> None:
    assert _jobs_for(path) == expected


@pytest.mark.parametrize(
    "path",
    ["README.md", "evals/README.md", "evals/results/run.json", "docs/troubleshooting.md", "app/frontend/banking-web/src/App.tsx"],
)
def test_unrelated_paths_select_no_job(path: str) -> None:
    assert _jobs_for(path) == set()


@pytest.mark.parametrize("dataset", sorted((ROOT / "evals" / "datasets").glob("*.json")), ids=lambda p: p.name)
def test_committed_datasets_select_a_job(dataset: Path) -> None:
    assert _jobs_for(dataset.relative_to(ROOT).as_posix())


def test_workflow_paths_cover_every_filter_pattern() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    block = text.split("paths: &relevant_paths", 1)[1].split("pull_request:", 1)[0]
    workflow_globs = re.findall(r'- "([^"!][^"]*)"', block)
    matchers = [_glob_regex(g) for g in workflow_globs]
    for patterns in FILTER_GROUPS.values():
        for pattern in patterns:
            probe = re.sub(r"\{([^,}]+)[^}]*\}", r"\1", pattern).replace("**", "x").replace("*", "x")
            assert any(m.match(probe) for m in matchers), pattern
