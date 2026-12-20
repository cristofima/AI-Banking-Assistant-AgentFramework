"""Typed contract for evals/judging/judges.json and the custom rubric definitions."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from banking_evals.resources import resource

Exclusion = Literal["whenNoToolCalled"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ExclusionRule(_Strict):
    when: Exclusion
    reason: str = Field(min_length=1)


class JudgeEvaluator(_Strict):
    """One evaluator of a case set. `explicit` ones run only for cases that list them under `cases`."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    builtin: str | None = Field(default=None, pattern=r"^builtin\.[a-z0-9_]+$")
    rubric: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]*$")
    blocking: bool = False
    explicit: bool = False
    exclusions: list[ExclusionRule] = []

    @model_validator(mode="after")
    def _one_source(self) -> JudgeEvaluator:
        if (self.builtin is None) == (self.rubric is None):
            raise ValueError("Declare exactly one of builtin or rubric")
        return self


class KnownFailure(_Strict):
    case_id: str = Field(alias="caseId", min_length=1)
    evaluator: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class EvaluatorExclusion(_Strict):
    evaluator: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CaseOverride(_Strict):
    """Per-case changes to the evaluators a case set runs by default."""

    add: list[str] = []
    exclude: list[EvaluatorExclusion] = []


class CaseSet(_Strict):
    source: str = Field(min_length=1)
    report: Literal["dispute", "mcp_replay", "azd"]
    evaluators: list[JudgeEvaluator]
    cases: dict[str, CaseOverride] = {}
    known_failures: list[KnownFailure] = Field(default=[], alias="knownFailures")

    def applies(self, evaluator: JudgeEvaluator, row: dict[str, Any]) -> bool:
        """Whether `evaluator` judges this exported row: case overrides first, then the declared exclusions."""
        override = self.cases.get(row["case_id"], CaseOverride())
        if evaluator.explicit and evaluator.id not in override.add:
            return False
        if evaluator.id in {item.evaluator for item in override.exclude}:
            return False
        return not any(rule.when == "whenNoToolCalled" and not row["has_tool_calls"] for rule in evaluator.exclusions)


class JudgesConfig(_Strict):
    schema_version: Literal["1"]
    case_sets: dict[str, CaseSet] = Field(alias="caseSets")


class RubricDimension(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    description: str = Field(min_length=1)
    weight: int | None = Field(default=None, ge=1, le=10)
    always_applicable: bool | None = None


class RubricScoring(_Strict):
    mode: Literal["likert", "boolean"]


class RubricDefinition(_Strict):
    """Matches the rubric file azd `ai eval evaluator create --from-file` and the SDK accept."""

    type: Literal["rubric"]
    scoring: RubricScoring
    pass_threshold: float | None = Field(default=None, ge=0, le=1)
    dimensions: list[RubricDimension] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _weights(self) -> RubricDefinition:
        weighted = [dimension.weight is not None for dimension in self.dimensions]
        if self.scoring.mode == "boolean" and any(weighted):
            raise ValueError("Pass/fail rubrics do not support weights")
        if self.scoring.mode == "likert" and any(weighted) and not all(weighted):
            raise ValueError("Weight every dimension or none")
        return self


def load_judges() -> JudgesConfig:
    return JudgesConfig.model_validate_json(resource("evals/judging/judges.json").read_text(encoding="utf-8"))


def load_rubric(name: str) -> RubricDefinition:
    """The rubric registered in Foundry under `name` is evals/evaluators/<name>.json."""
    return RubricDefinition.model_validate_json(
        resource(f"evals/evaluators/{name}.json").read_text(encoding="utf-8"),
    )


def judges_schema() -> dict[str, Any]:
    return JudgesConfig.model_json_schema(by_alias=True)


def schema_text() -> str:
    return json.dumps(judges_schema(), indent=2, sort_keys=True) + "\n"
