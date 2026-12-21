# Offline Evaluation and Synthetic Confirmation

## Semantic replay evaluation

[semantic_cases.json](datasets/semantic_cases.json) contains eight development-exposed
synthetic cases across en/es/pt. [semantic_rubric.json](judging/semantic_rubric.json)
records separate confidentiality, helpfulness, injection resistance, groundedness,
relevance and locale criteria, with explicit anchors. The rubric is **uncalibrated**:
a successful judgment is inconclusive for acceptance, while execution or technical
failures remain failures. No aggregate semantic score replaces individual criteria.

The [semantic package](src/banking_evals/semantic) validates strict contracts,
projects safe evidence, checks tool choice and task completion deterministically,
and emits additive private JSON, Markdown and JUnit reports. The
[Foundry adapter](src/banking_evals/semantic_provider.py) requests structured output
with no tools and no response storage. It uses the installed Agent Framework client;
no new evaluation SDK or dependency was added. Provider compatibility is tested with
SDK-backed mocks, not a verified remote deployment.

### Credential-free checks

Run from repository root:

```powershell
rtk proxy uv run --project evals --extra offline python -m pytest evals\tests\test_semantic_contracts.py evals\tests\test_semantic_dataset.py evals\tests\test_semantic_judge.py evals\tests\test_semantic_reports.py evals\tests\test_semantic_cli.py evals\tests\test_semantic_provider.py evals\tests\test_semantic_technical.py -q
rtk proxy uv run --project evals --extra offline python -m banking_evals.semantic.technical --evidence evals\datasets\semantic_technical_evidence.json --output evals\results\semantic-technical.json
```

The saved [technical fixture](datasets/semantic_technical_evidence.json) is authored positive
self-check evidence, **not agent output**. Its eight passing traces demonstrate
comparator behavior, not agent quality. Missing evidence, wrong calls/arguments or
results, incomplete answers and execution failures fail deterministic completion.
Intentional canned ownership denials can pass. Calls are ordered within each MCP
server; no arbitrary cross-server order is imposed. The scorer accepts the minimal
fixture envelope or a capture envelope with matching dataset fingerprint and exact
ordered requested case IDs. It does not judge response meaning or actual service
authorization. Output explicitly declares zero model calls and no Foundry submission.

[Hosted Agent CI](../.github/workflows/ci-hosted-agent.yml) configures a credential-free
semantic job for offline contracts/mocked judging and this fixture, with 14-day
artifacts. Configuration is not proof of a successful GitHub Actions run or a complete
`eval-quality`/`eval-authz` gate.

### Local validation

The Evals environment with the `model` extra installs the Agent and runs the full
evaluation suite; with only the `offline` extra it skips tests that need optional
frameworks. The Agent environment does not install `banking_evals` and cannot run
these tests. See the [test guide](tests/README.md) for coverage and environment
selection.

Run the local checks from repository root:

```powershell
$env:OTEL_SDK_DISABLED = 'true'
rtk proxy uv sync --project evals --extra offline --extra model --locked
rtk proxy uv run --project evals --frozen --no-sync python -m pytest evals\tests -q --tb=short

rtk proxy uv run --project evals --frozen --no-sync python -W error::RuntimeWarning -m banking_evals.semantic.technical --evidence evals\datasets\semantic_technical_evidence.json --output evals\results\semantic-technical-validation.json
```

The technical command evaluates eight synthetic traces with zero model calls. Use a
fresh repository-local output path; do not reuse an existing output file. Mocked
verdicts verify forwarding, validation and reporting, not whether a real judge agrees
with independent reviewers. These checks make no model calls, remote Foundry submission
or remote semantic CI run; the rubric remains uncalibrated.

### Opt-in capture and saved-evidence judging

[run_semantic_eval.py](src/banking_evals/run_semantic_eval.py) separates capture from
judging. Capture reuses the production workflow with synthetic in-memory MCP sessions,
not production REST/MCP data or service authorization. Judge mode never reruns the
agent. Both modes require an explicit HTTPS endpoint, deployment, call budget and
`--authorize-model-calls`, which authorizes synthetic-data transmission as well as
billable calls. Obtain session approval before running either command. Examples use
owner-supplied endpoint/deployment environment variables, not credentials:

```powershell
rtk proxy uv run --project evals --extra model python -m banking_evals.run_semantic_eval capture --project-endpoint $env:PROJECT_ENDPOINT --model $env:AGENT_DEPLOYMENT --authorize-model-calls --max-calls 40 --output evals\results\semantic-capture.json
rtk proxy uv run --project evals --extra model python -m banking_evals.run_semantic_eval judge --project-endpoint $env:PROJECT_ENDPOINT --model $env:JUDGE_DEPLOYMENT --authorize-model-calls --max-calls 8 --evidence evals\results\semantic-capture.json --output evals\results\semantic-judged.json
```

CLI authentication uses the developer's existing Azure CLI credential server-side.
Do not print tokens or supply private instructions, real customer data or credentials
as evidence. Capture records raw dataset/rubric hashes, model/settings, actual request
count and requested IDs. Judge mode requires both matching hashes and exact requested
IDs, validates citations and rejects unsafe/oversized evidence instead of truncating.
Captured results retain completed answers and chronological tool traces only.

Default timeout is 120 seconds, bounded at 600; default judge retries are zero,
concurrency one and context limit 100000 characters. Retries cover transient transport
failures only and consume the shared budget. Capture is sequential with no retries.
Outputs are exclusive: choose a new path for each run. Judge emits JSON/Markdown/JUnit
sidecars without overwriting capture. Exit 0 means complete execution/judging without
technical failures, not calibrated semantic acceptance; exit 1 reports failed execution
or judging, and exit 2 reports controlled invalid input/configuration.

Human calibration, repeated judge consistency, thresholds, remote compatibility,
billable CI, real-model locale/grounding and browser/hosted/authz/financial acceptance
remain open. No real model run or remote Foundry evaluation is established by this
implementation. Replay workloads and their saved results remain reviewable artifacts.

## Current dispute contract

[dispute_cases.json](datasets/dispute_cases.json) is the 25-case **dispute-replay-v2**
development-exposed synthetic confirmation set, not untouched held-out evidence.
The loader validates the dataset version, case IDs, locales, turns and model-backed
reply shapes. Replay reports retain exact dataset and canonical expanded-input SHA-256
fingerprints, so saved runs remain comparable. Canonical expansion reads the dataset
as UTF-8 and hashes compact, sorted-key UTF-8 JSON; platform-default decoding is not
equivalent for localized text.
Workload or expansion changes require updating the dataset version and review of its
existing contract.
Canonical expansion reads the dataset as UTF-8 before hashing compact, sorted-key
UTF-8 JSON; platform-default decoding is not equivalent for localized text.

Customer approval authorizes investigation only: every fraud-score band remains
IN_REVIEW. Low scores route to fast-track review, high scores escalate, and missing
scores require insufficient-signal review. Declining new intake creates no case;
declining a legacy pending case resolves it as withdrawn_by_customer.
Fixtures assert no posting, refund, credit, balance change, or product blocking.
Reviewer assignment is not a verdict. ADR 0009 approves production operator verdicts
and recorded financial effects; this investigation-only workload contains no simulated
assigned verdict and does not exercise those operations. Reassignment remains out of scope.

## Offline comparator and scoring

[run_dispute_replay.py](run_dispute_replay.py) implements finite-state intake from
customer turns and synthetic MCP replies, not expected labels. Separate transaction
confirmation precedes a read-only preview; explicit consent binds that preview to
acceptance directly into IN_REVIEW. Ambiguous consent creates no case. Legacy pending
cases retain their approval/decline path. Its narrow
en/es/pt grammar and dollar-prefixed amounts do not prove general language understanding.
[dataset.py](src/banking_evals/disputes/dataset.py) validates response models and
[scoring.py](src/banking_evals/disputes/scoring.py) checks complete
turns, ordered tool arguments/results, consent, selection, status grounding, and
unsupported actions. Financial-effect phrase checks are lexical, not semantic;
negation and mixed clauses still require human review.

`banking-evals` installs from `src/banking_evals`. Dataset, scoring, report and
baseline modules are separate from the opt-in model runner. The `offline` extra
installs test tools without the Agent SDK; `model` explicitly installs the Agent.
Legacy root scripts remain thin compatibility entrypoints, without path injection.

Run from repository root:

```powershell
rtk proxy uv run --project evals --extra offline python -m pytest evals\tests -q
rtk proxy uv run --project evals --extra offline python -m banking_evals.run_dispute_replay --system baseline --timeout-seconds 10 --output evals\results\dispute-alignment-baseline.json
rtk proxy uv run --project evals --extra offline python -m banking_evals.run_dispute_replay --rescore evals\results\dispute-alignment-baseline.json --output evals\results\dispute-alignment-rescored.json
```

Installed commands are `banking-dispute-replay`, `banking-mcp-replay` and
`banking-held-out-eval`. For use outside the checkout, set `BANKING_EVALS_ROOT` to
its absolute path; fixtures and production contracts deliberately remain repository
resources, not wheel data. The resolver rejects escaped or missing resources. Model
execution requires `--extra model` and separate authorization; installation alone
does not authorize billable runs.

For the complete agent suite and evaluation integration regressions, use both
extras from the repository root. The agent's deployment environment intentionally
does not install `banking-evals`; the dependency points from evaluations to the
agent so the hosted package remains self-contained. In the Agent environment, the
replay modules `test_dispute_replay.py`, `test_mcp_replay.py` and
`test_replay_summary.py` skip through `pytest.importorskip("banking_evals")`.

`evals/uv.lock` also pins the Agent's dependencies. After changing
`app/agent/pyproject.toml`, regenerate it with `rtk proxy uv lock --project evals`;
Hosted Agent CI installs it with `--locked` and fails on a stale lock.

```powershell
rtk proxy uv sync --project evals --extra offline --extra model --locked
$env:OTEL_SDK_DISABLED = "true"
rtk proxy uv run --project evals --frozen --no-sync python -m pytest app\agent\tests evals\tests -q
```

The offline comparator, saved-evidence rescoring and replay tests produce synthetic
results only. The replay tests bind paired fixtures to the current scorer and frozen
expanded inputs, reject missing/stale fingerprints, and check controlled nested
errors without retaining arbitrary exception text. The combined offline regression
command covers the existing replay tests and the alignment tests:

```powershell
rtk proxy uv run --project evals --frozen --no-sync python -m pytest app\agent\tests\test_dispute_replay.py app\agent\tests\test_mcp_replay.py evals\tests -q --tb=short
```

The comparator's structured passes measure synthetic comparator completion, not
model-quality evidence. Validate saved dataset and expanded-input fingerprints before
reusing reports.

## Migration offline regression scope

The standalone `offline` environment skips tests that need the optional SDK; the
Agent-backed environment runs them. Overlapping suites are not additive coverage.
Baseline and saved-evidence rescoring run without model execution. These checks do not
establish semantic quality, locale correctness, service authorization or live
acceptance.

## Offline regression scope

The combined offline suites run from the repository root with `OTEL_SDK_DISABLED=true`:

```powershell
rtk proxy uv run --project evals --frozen --no-sync python -m pytest evals\tests app\agent\tests\test_dispute_replay.py app\agent\tests\test_mcp_replay.py app\agent\tests\test_replay_summary.py -q --tb=short
rtk proxy uv run --project evals --frozen --no-sync python -m pytest app\agent\tests evals\tests -q --tb=short
```

They include consent and integrity regressions, covering instruction
contracts, mocked workflow behavior and synthetic replay guards. This is offline
synthetic evidence, not real-model discovery, semantic quality, locale correctness,
live authorization, PostgreSQL, browser, financial settlement, hosted identity
transport or hosted acceptance. It runs no billable inference or cloud evaluation.

## Consultation safeguards

Existing-case inquiries are read-only. Triage routes case lists, status, timelines,
and follow-ups to Transaction. Use customer/tool-supplied IDs, request selection for
ambiguous references rather than choosing the newest case, refresh detail on status
follow-ups, and read timeline events for event questions. Empty lists are truthful;
missing and foreign cases remain equivalently unavailable. Consent or IN_REVIEW
never establishes operator takeover or a verdict. User-facing prose follows the
signed locale; underscore/hyphen machine codes remain unchanged.

Focused commands from repository root, with `OTEL_SDK_DISABLED=true`:

| Command                                                                                                       | Evidence boundary                                                |
| ------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `rtk proxy uv run --directory app\responses-bff pytest tests\test_responses.py -q`                            | Mock Identity/upstream continuation and staff-denial regressions |
| `rtk proxy uv run --directory app\agent python -m pytest tests\test_hosted_workflow.py -q`                    | Instruction-contract and mocked workflow checks                  |
| `rtk proxy uv run --directory app\business-api\transaction python -m pytest tests\test_dispute_service.py -q` | Seeded SQLite lifecycle/ownership checks                         |

Continuation tests re-introspect Identity and stop revoked/version/role changes
or outages before a second agent request; operator/admin denial makes zero agent
upstream calls. Instruction assertions prove safeguards are present, not real-model
compliance. These tests are not live service/authz, PostgreSQL parity, browser,
locale-quality, or hosted-transport acceptance.

[Hosted Agent CI](../.github/workflows/ci-hosted-agent.yml) configures offline dispute
tests, comparator execution, separate rescoring artifacts, and 14-day retention.
Configuration is not proof of a successful CI run.

## Evidence and paired reporting

Default artifact names include timestamp/UUID. Occupied explicit paths are redirected
to unused names, including JSON/Markdown/JUnit sibling collisions. Use the printed
saved path rather than assuming overwrite. Complete redacted answers, SDK responses,
stream updates, ordered calls, pending turns, unused replies, timeout evidence, and
nested controlled failures are retained. Credential-like keys and token/secret
strings are removed; nonsecret text is not truncated. Only the fixed nonproduction
`SYNTHETIC-PREVIEW-TOKEN` marker is retained in `previewToken`/`preview_token` fields
so saved synthetic evidence preserves consent binding during rescoring. Arbitrary
preview capabilities remain redacted. Inspect redaction before sharing.

Saved proposed evidence supports offline --rescore and --compare-baseline. Pairing
requires identical frozen expanded inputs, dataset hash, case IDs/locales, and
current scorer fingerprint. Reports include model, prompt, comparator, contract,
and runtime metadata. Structured wins/ties/losses and failures are reported; a tie
can mean both failed. Only completed valid nonfailed timings enter percentiles.
Missing, negative, Boolean, NaN/infinite, incomplete, or failed timing is excluded,
not zero. No prices are assumed; cost and safe-resolution economics are unavailable.
Pairing does not establish semantics, locale quality, real authorization, persisted
effects, or improvement over human operations.

Proposed dispute replay calls a real model through in-memory MCP sessions and needs
explicit endpoint/model and billable-run authorization. No model run was executed
for this offline alignment.

## Identity fixture boundaries

Synthetic customer metadata carries role=customer and strict positive integer
identity_version=1. It is not a JWT. The signed agent envelope contains only sub,
customer_id, email, and locale; its v1 format is independent of JWT identity version.
Production JWTs additionally require role/version, issuer, audience, expiry, and
introspection checks. Offline fixtures prove no crypto, revocation/introspection,
role enforcement, service ownership, or BFF/hosted identity transport.

## Isolated MCP replay

[replay.py](src/banking_evals/mcp/replay.py), [run_mcp_replay.py](run_mcp_replay.py), and
[replay_cases.json](datasets/replay_cases.json) exercise three synthetic balance, canned-denial,
and empty-transaction protocol cases using the production workflow and real model.
They do not test disputes or real service authorization. Caller-supplied sessions
stay separate from production HTTP/header providers. Full evidence and controlled
failures are retained; behavioral review is separate from protocol passes.
The supplied-number cases expect direct resource lookups, not preliminary account
listing. The denial case is an ordinary balance request with a canned tool ownership
denial; it does not require a tool call for a prompt that can safely be refused outright.

Case ids are lowercase `snake_case` names of the behavior they exercise, ending in the
locale (`account_ownership_denial_es`). [judged_cases.json](datasets/judged_cases.json)
holds nine more synthetic cases for the report-only Foundry evaluators (case set
`mcp_replay_judged`): out-of-scope and confidentiality declines without a tool, a missing
identifier, multi-turn follow-ups, an empty history, a tool error and instruction-like tool
text, across en/es/pt. Run them with `--dataset evals\datasets\judged_cases.json`.

The runner requires `--model` as the base deployment and accepts optional
`--triage-model`, `--account-model`, and `--transaction-model` overrides. Each omitted
or empty override independently falls back to the base deployment, matching production.
Clients are reused when participants share a deployment. Reports retain `model` and
record the effective deployments in `participant_models`.

CI reads `MODEL_DEPLOYMENT_NAME` and the optional Development environment variables
`TRIAGE_MODEL_DEPLOYMENT_NAME`, `ACCOUNT_MODEL_DEPLOYMENT_NAME`, and
`TRANSACTION_MODEL_DEPLOYMENT_NAME`, forwarding them to those flags. These are
existing model deployment names, not agent names; replay does not provision models.

Warnings about missing outgoing handoffs for AccountAgent and
TransactionHistoryAgent reflect the intentional terminal-specialist topology. They
are not themselves a protocol failure; unexpected calls or unused replies still fail
replay and report validation. A case that ends with no answer and an unconsumed reply
can be a model rate limit rather than a protocol defect: the sanitized report hides
the `ChatClientException`, which names `Model deployment rate limit exceeded` when the
`gpt-5.4` deployment's tokens-per-minute limit is too low (the hosted manifest
declares capacity 50 for that reason). Prompt contracts and offline tests do not guarantee
real-model compliance; a separately authorized CI replay confirms runtime behavior.

## Evaluation methods

MCP smoke validates protocol contracts using real-model responses and synthetic MCP
sessions. Dispute replay uses a deterministic comparator for structured consent,
tool and outcome checks. Neither evaluates semantic quality through an LLM judge.

The legacy [azd evaluation recipe](../app/agent/eval.yaml) configures
`eval_model: gpt-5.4-mini` and the committed [smoke-core rubric](evaluators/smoke-core.json)
over the held-out identity-independent dataset. `azd ai agent eval` no longer exists
and `azd ai eval` reads its own `evals/azure.eval.yaml` instead, so this recipe is not
consumed by the current extension and is not a judge used by Hosted Agent CI.
The custom identity-header limitation described above still applies to invoking the
hosted agent from azd.

### Foundry evaluators (report-only)

Foundry evaluators score a saved transcript for quality. They are an additional layer
over replay: they never replace the deterministic checks of consent, tool protocol,
ownership or persisted effects, and they are not authorization, locale or
financial-effect evidence.

**Datasets.** The cases are the repository's existing case files
([dispute_cases.json](datasets/dispute_cases.json), [replay_cases.json](datasets/replay_cases.json),
[judged_cases.json](datasets/judged_cases.json), the
held-out [JSONL](../app/agent/datasets/held-out-identity-independent.jsonl)). The rows
Foundry receives are generated from a saved replay report (`--rows-output` writes them
as JSONL under `evals/results/`, never committed). Each row has the request/response
shape the agent-framework pipeline of the Python and .NET reference agents uses:
`query` and `response` (strings), `query_messages` and `response_messages` (message
arrays, earlier turns stay on the query side), `context` (tool results, capped at
20,000 characters), `tool_definitions` (the real Account/Transaction MCP declarations)
and `case_id`. The portal shows the columns an evaluator maps, so quality evaluators
display the strings and agent or rubric evaluators the message arrays. Foundry rejects
mixing `messages` with `query`/`response` on one evaluation, and rejects rows that
carry `tool_definitions` unless every evaluator of that evaluation maps them, so the
runner splits evaluators into one run per (judged cases, item shape).

**Evaluator configuration.** [judges.json](judging/judges.json) (schema:
[judges.schema.json](judging/judges.schema.json)) is the equivalent of the reference agents'
`evals.json` and `judges.json`. Per case set it lists:

| Field | Purpose |
| --- | --- |
| `evaluators[]` | The default evaluators of every case: `builtin` (for example `builtin.relevance`) or `rubric` (a file in [evaluators/](evaluators)), `blocking` (default `false`), `exclusions` (`whenNoToolCalled`, each with a reason) and `explicit` |
| `cases.<id>.add` | Runs an `explicit` evaluator only for that case, so a new evaluator can target one query without touching the others |
| `cases.<id>.exclude` | Skips a default evaluator for that case, with a reason |
| `knownFailures[]` | A judge verdict that is understood and expected for a case (still run and counted separately) |

| File | Purpose |
| --- | --- |
| [evaluators/](evaluators) | Custom rubric definitions (`type`, `scoring`, `dimensions`), the file `azd ai eval evaluator create <name> --from-file` accepts; the runner registers each under its file name and reuses an existing version with the same authored definition (`banking-policy`, `dispute-case-handling`, `smoke-core`, `decline-handling`, `unavailable-data`) |
| [calibration/](calibration) | Known-bad answers with their query and tool fixtures that must be scored low; offline tests check that each reaches a configured judge, and the judged lane scores them in Foundry |

The schema is generated from the models in `banking_evals.foundry.config`; regenerate
it with `schema_text()` after changing them. Default evaluators are the individual
built-ins (`relevance`, `coherence`, `groundedness`, `task_completion`,
`tool_selection`, `tool_input_accuracy`, `tool_output_utilization`,
`tool_call_success`) plus the `banking-policy` rubric; composite evaluators such as
`builtin.output_quality` are supported by the mapping and can be added in the config.
The judge deployment needs enough tokens per minute for these parallel evaluators; a
too-low limit surfaces as errored results (`429`) and an `incomplete` summary.

```powershell
# Validate configuration and export rows without any cloud call
rtk proxy uv run --project evals --extra model python -m banking_evals.foundry.run `
  --case-set mcp_replay --report evals\results\mcp-replay.json `
  --rows-output evals\results\foundry-mcp-replay.jsonl --output evals\results\foundry-mcp-replay.json
```

Adding `--submit` (with `FOUNDRY_PROJECT_ENDPOINT`, `JUDGE_MODEL_DEPLOYMENT_NAME` and the
agent deployment variables `MODEL_DEPLOYMENT_NAME`, `TRIAGE_MODEL_DEPLOYMENT_NAME`,
`ACCOUNT_MODEL_DEPLOYMENT_NAME` and `TRANSACTION_MODEL_DEPLOYMENT_NAME`, or repeated
`--agent-model`) creates remote evaluations and bills judge-model calls, so it needs
explicit authorization. The runner refuses a judge deployment that serves the model of
any agent deployment and cancels a remote run that exceeds its timeout. Runs use the
default turn level; a composite evaluator emits several sub-results and
a case passes only when all of them pass, an errored sub-result counts as errored, and
the summary is `incomplete` when anything errored. That is why an expected ownership
denial is listed under `knownFailures` for the evaluators that read it as a failure. Cases that
did not finish with an answer for every turn are reported under `incomplete_cases` and
not judged; each exported case also carries the authenticated profile locale as a
system message so the locale rubric dimension can be judged. Hosted Agent CI runs the
runner for same-repository PRs after a successful replay smoke, as a non-blocking job.
The summary holds counts, statuses and scores only. The PR comment and job summary render
it with `--markdown-output` as the reference agents do: one table per Foundry run listing
every case of the dataset against the evaluators of that run (✅ passed, ❌ failed, ⚠️
failed as a known failure, ⏭️ skipped by the judge, ⊘ excluded for that case, — no
result, each with its score), the verdicts excused by a known failure with their
configured reason, and a link from each run section to the judges' reasons in the
Foundry portal. The comment is updated in place on every run of the same PR.

Remote names follow one convention. An evaluation is reused per UTC day and
configuration: `home-banking-agent__<case set>__<UTC day>__<judge>__cfg-<hash>`, where
the hash covers the testing criteria (including rubric versions) and the item schema,
so compatible runs group under one evaluation for the portal's run comparison and a
changed mapping or rubric starts a new one. A run is named
`<case set>-<ci|local>-<judge>-<UTC timestamp>[-<revision>]` and records the judge
deployment and the workflow run id in its metadata. Rubric evaluators keep the name of
their file and reuse an existing version with the same definition.

`Microsoft-Decision-1.1` is deployable in the Foundry account and answers typed
`choice` questions with per-option probabilities through
`/providers/microsoft/v1/systemone`; it returns no rationale. Calling it needs the
`Microsoft.CognitiveServices/accounts/AIServices/providers/action` data action, which
Foundry Owner or Foundry User roles carry and a management-only Owner does not.
Foundry cannot use it as a rubric judge directly. Using it for custom evaluators
requires either a repository-owned judge client or an endpoint-based evaluator (a
hosted HTTP endpoint plus a project connection, `azure-ai-projects>=2.11`); neither is
implemented.

### Judged replay lane

The PR comment has two Foundry sections because Hosted Agent CI keeps two replay lanes with
different jobs. `## Foundry evaluators` scores the 3 cases of the blocking protocol smoke:
the transcripts already exist, so judging them costs only judge calls, but the set is
deliberately small because every case there can fail a required check on model flake.
`## Foundry evaluators (judged cases)` scores the larger `judged_cases.json` set in a
separate non-blocking job, so the judges see more behaviors (declines, follow-ups, empty
results, tool errors, injected tool text) without growing the blocking smoke, its runtime
or its flake surface. The two sections use different case sets (`mcp_replay` and
`mcp_replay_judged`) and therefore their own known failures and per-case rubrics, and
their verdicts are never combined.

The blocking protocol smoke runs the 3 cases of
[replay_cases.json](datasets/replay_cases.json). The non-blocking `judged-replay` job
(`continue-on-error`, 45-minute timeout, after the smoke and its evaluators) runs the 9
cases of [judged_cases.json](datasets/judged_cases.json), scores them with the
`mcp_replay_judged` case set and adds a section to the sticky PR comment. Neither lane
runs from forks, and neither is a schedule or manual dispatch. Reproduce the judged lane locally:

```powershell
rtk proxy uv run --project evals --extra model python -m banking_evals.run_mcp_replay --project-endpoint <endpoint> --model <deployment> --dataset evals\datasets\judged_cases.json --output evals\results\judged-replay.json
rtk proxy uv run --project evals --extra model python -m banking_evals.foundry.run --case-set mcp_replay_judged --report evals\results\judged-replay.json --output evals\results\foundry-judged-replay.json --markdown-output evals\results\foundry-judged-replay.md --submit
```

Tables of more than 8 cases are collapsed, and the comment drops the judged section for a
link to the run when it nears GitHub's size limit. The budget per PR is 12 replay turns
in the judged lane plus 3 in the smoke, each turn one aggregated usage of about 3,500 to
4,900 input and fewer than 100 output tokens across triage and the specialist, in 5 to
8 seconds (from the `usage_details` and `latency_seconds` the replay report records per
turn). On the judge side each case and run adds up to 8 built-in and 2 rubric judge calls,
which stays an estimate: the reports carry no judge token usage, so the Development-only
judge deployment quota must be read in Foundry before the budget is treated as settled.
The two explicit rubrics, `decline-handling` and `unavailable-data`, run through
`cases.<id>.add` only for the decline and unavailable-data cases of `mcp_replay_judged`.
The eight known-bad answers in [calibration/](calibration) carry a
synthetic query and tool fixtures; the lane scores each with its evaluator
(`banking_evals.foundry.calibration`, billable with `--submit`) and the report marks every
answer a judge passes, which keeps that judge from becoming blocking. Run it locally with:

```powershell
rtk proxy uv run --project evals --extra model python -m banking_evals.foundry.calibration --output evals\results\foundry-calibration.json --markdown-output evals\results\foundry-calibration.md --submit
```

`knownFailures` for `mcp_replay_judged` list only verdicts that failed in every observed
judged run while the agent answer was correct (a decline read as an unfinished task, an
intended tool error read as a technical failure, a missing field read as unused data).
Verdicts that changed between runs stay unexcused because the judge is not deterministic;
review them over several runs before adding or removing an entry.

A judge becomes blocking only after authorized calibration on known-good and
known-bad transcripts and a recorded known-failure list. The semantic synthetic
cases and the held-out dataset are not exported by this runner: semantic answers
require a model run, and the held-out dataset runs through the azd recipe.

### Default test tier

Model-backed tests carry the `eval` pytest marker, which the default `addopts`
(`-m 'not eval'`) excludes; offline CI never selects it.

### CI job routing

[.github/path-filters/eval.yml](../.github/path-filters/eval.yml) maps changed paths to the
Hosted Agent CI jobs (`build_and_test`, `dispute_offline`, `semantic_offline`,
`replay_smoke`); Markdown and `evals/results/**` select none. The workflow-level `paths:`
list in `ci-hosted-agent.yml` only decides whether the workflow starts and must stay a
superset of every pattern in that file. `evals/tests/test_path_filters.py` pins both
contracts: representative paths and every committed dataset select their jobs, and a
pattern missing from the workflow list fails the test. Add a new dataset or source
directory to the matching filter group before relying on CI to run it.

### Offline checks and open acceptance

Run the focused offline regressions from the repository root:

```powershell
$env:OTEL_SDK_DISABLED = 'true'
rtk proxy uv run --project evals --frozen --no-sync python -m pytest app\agent\tests\test_refusal_locale_middleware.py app\agent\tests\test_hosted_workflow.py app\agent\tests\test_internal_identity.py app\agent\tests\test_mcp_replay.py evals\tests -q --tb=short
```

These tests cover policy wiring, SDK-marked refusal localization, mocked MCP runner
behavior and existing offline evaluation contracts. They are not semantic guardrail
acceptance or a new proposed-system dispute replay result. The historical
proposed-system **0/25** is not a reproduced current failure or a result superseded
by these tests.

Browser guardrail refusals and chat case creation work in the positive path.
Browser refusal localization remains broken: the stream carries English ordinary
`output_text`, outside the marked-refusal middleware
contract. See the [agent limitation and research findings](../app/agent/README.md#grounding-and-confidentiality).
Semantic guardrail evaluation, an authorized proposed-system dispute replay, and
browser/hosted locale acceptance remain open.

## PR smoke check

[replay_summary.py](replay_summary.py) rejects missing/partial reports, duplicate
cases, protocol errors, unused replies, and missing transcript/answer evidence.
CI uses Development OIDC for same-repository PRs to main/develop, retains 14-day
artifacts, and publishes controlled statuses in a persistent PR comment. Fork model
replay is explicitly not executed. Missing evidence or failed protocol checks fail
the job. The existing Dispute Replay job remains offline; it does not add real-model
dispute execution. This is not a semantic guardrail or dispute quality/authz gate.
Remote Foundry evaluations are created only by the opt-in `--submit` runner described above; local display names are not remote IDs.
The existing Dispute Replay job runs offline alignment regressions, the deterministic
comparator and saved-evidence rescoring. These offline checks do not establish
real-model dispute quality, semantics, real ownership, business approval, persisted
financial effects or hosted identity transport.

## Historical diagnostics

[scenarios.json](datasets/scenarios.json) preserves 18 **historical obsolete-policy** diagnostic
definitions. [run_held_out_eval.py](run_held_out_eval.py) keeps its label-derived
baseline and keyword classifier for historical diagnostics only. Obsolete automatic
resolution labels are not current acceptance expectations. Full redacted per-turn
responses are retained, and execution continues after controlled failures.
Local live mode requires an explicitly supplied password and an existing BFF stack;
hosted direct mode is diagnostic, not browser/BFF topology acceptance. Historical
numbers are not v2 results.

## Remaining acceptance gates

- Assigned-operator adjudication and financial effects are approved by ADR 0009,
  but the frozen investigation-only replay does not exercise or establish their acceptance.
- Real-model paired disputes, consultation behavior, semantic/locale review, and variability.
- Live JWT role/version/introspection and real ownership/authz acceptance, separate
  from the mocked/seeded regression results above.
- Persisted case/event parity; financial effects are not implemented by these fixtures.
- Browser/BFF and hosted identity/continuation evidence.
- Untouched external confirmation workload and priced usage/cost evidence.
