# Banking Assistant: Grounded Inquiries and Transaction Disputes

An AI-first banking customer-service prototype for the **Factored AI & Data
Hackathon 2026**, extending Microsoft's public
[banking assistant sample](https://github.com/Azure-Samples/agent-openai-python-banking-assistant).
It focuses on one workflow: explain owned accounts and transactions, obtain explicit
consent for a card-transaction dispute, and hand the case to an accountable human
operator. Banking inputs are synthetic dataset records persisted in PostgreSQL,
not live bank or payment-processor data. The hackathon has concluded; ongoing
engineering follows the [development roadmap (#24)](https://github.com/cristofima/AI-Banking-Assistant-AgentFramework/issues/24)
and its linked issues. Challenge alignment below is historical context, not the
current implementation or acceptance queue.

[Workflow](#customer-and-operator-workflow) · [Architecture](#architecture) ·
[Challenge alignment](#factored-challenge-alignment) · [Run locally](#run-locally) ·
[Guides](#documentation-map)

## Problem and scope

An unfamiliar transaction requires more than an answer: the customer needs the
correct transaction context, control over initiating a dispute, and an auditable
path to review and resolution. This prototype connects conversational assistance
with the same ownership-checked services used by the banking UI.

The model handles natural-language intake, domain handoffs and explanations.
Deterministic services enforce authentication, ownership, eligibility, consent,
review routing and recorded effects. A model-generated answer never grants
permission, decides dispute legitimacy or proves financial settlement. Scope is
intentionally limited to Account/Transaction inquiries and one dispute case layer;
there is no payment agent, invoice upload, lending decision or autonomous verdict.

## Customer and operator workflow

1. **Inspect:** the customer signs in and browses owned accounts/cards or asks the
   assistant about balances and transactions. The product catalog and detail page
   provide scoped, paginated history and filters; retired Analytics/Cards/Investments
   routes redirect to the catalog.
2. **Clarify or stop:** an ambiguous transaction needs clarification. Foreign or
   missing resources do not disclose another customer's data; unsupported operations
   return an explicit unavailable outcome rather than fabricated results.
3. **Consent:** chat or a transaction-row action produces an owned, read-only dispute
   proposal. Preview and decline create no case/events. Acceptance atomically records
   intake, consent and routing in `IN_REVIEW`. Cases accepted through the UI continue
   in chat by readback, without recreation or second consent. Legacy pending cases
   retain their approval path.
4. **Review:** stored synthetic `fraud_score` routes review; low, high and missing
   scores never establish legitimacy or automatically resolve a case. A real operator
   claims a case exclusively and submits a reasoned, versioned verdict.
5. **Record the outcome:** invalid cases become `RESOLVED_INVALID`. Valid cases stay
   `PENDING_EFFECTS` until compensation posting and runtime balance effects succeed,
   then become `RESOLVED_VALID`. Debit allocation uses eligible owned same-currency
   savings/checking accounts; credit compensation reduces card debt. Card protection
   is separately audited application state, not external processor enforcement.
   A single post-resolution recommendation supports explicit opt-out.

Customer case list/detail/timeline pages and the operator queue/detail workspace
expose persisted progress. Administrator pages manage fixed-role operator identities
and customer lifecycle; staff cannot use customer chat or customer financial endpoints.
See the [Transaction contract](app/business-api/transaction/README.md),
[frontend guide](app/frontend/banking-web/README.md) and
[recorded-effects decision](docs/adr/0009-operator-verdicts-with-recorded-financial-effects.md)
for routes, recovery, concurrency and policy details.

## Architecture

```mermaid
flowchart LR
    Browser[React banking web] -->|login, profile, admin, customer chat| BFF[Responses BFF]
    BFF -->|identity and introspection| Identity[Identity]
    BFF -->|verified identity and Responses| Agent[Account/Transaction handoff workflow]
    Agent -->|delegated OAuth or compatibility HMAC| Account[Account REST/MCP]
    Agent -->|delegated OAuth or compatibility HMAC| Transaction[Transaction REST/MCP]
    Browser -->|customer JWT: accounts and cards| Account
    Browser -->|customer/operator JWT: history and cases| Transaction
    Identity --> DB[(PostgreSQL)]
    Account --> DB
    Transaction --> DB
```

- **Identity:** persisted Argon2 credentials, fixed customer/operator/admin roles,
  short-lived HS256 JWTs, lifecycle and identity-version revocation. Separate RS256
  MCP OAuth issuance uses externally supplied PEM locally or a version-pinned,
  non-exported RSA key in Azure Key Vault remotely.
- **BFF:** database-free Identity facade and customer Responses stream proxy.
  Consumers check current identity on each protected request and fail closed on
  Identity unavailability. Application JWTs and agent-to-MCP bearers are separate.
  OAuth S256 exchange and session-bound downstream grants remain server-side in memory;
  browser storage never receives MCP tokens. No automatic refresh is implemented.
- **Agent:** Microsoft Agent Framework `HandoffBuilder` with triage, Account and
  Transaction specialists. Disputes are a service workflow, not another specialist.
  The [hosted manifest](app/agent/azure.yaml) declares the `gpt-5.4` deployment that
  all three agents select. Per-agent deployment settings select
  models, with a shared fallback;
  declarations do not establish available cloud capacity. Local MCP can opt into
  Identity-issued RS256 OAuth with a one-hour lifetime; HMAC remains the default
  compatibility mode. OAuth Toolbox stays blocked pending native per-user binding.
- **Persistence/deployment:** shared SQLModel tables and a reproducible CSV pipeline.
  Root Terraform defines five App Services (Identity, Account, Transaction, BFF,
  web), PostgreSQL, Key Vault, Blob storage, monitoring and Foundry resources.
  Every App Service uses an explicit name binding; the hosted agent has a separate
  azd project.

The [architecture map](ARCHITECTURE.md) explains where changes belong;
[ADRs](docs/adr/README.md) document the decisions and tradeoffs.

## Factored challenge alignment

The [published challenge and evaluation dimensions](https://www.factored.ai/careers/ai-data-hackathon#Submission-requirements)
prioritize a focused banking workflow, justified AI usage, secure tools, human
oversight and explicit autonomy/accuracy/latency/cost tradeoffs. The table separates
implementation from evidence still needed; it is not a claim of production readiness.

| Dimension          | Current contribution and detail guide                                                                                                                                         | Evidence boundary / remaining work                                                                                                                                 |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Technical Judgment | Separate Identity/BFF/REST/MCP boundaries; deterministic consent, ownership, operator verdicts and effects. [ADRs](docs/adr/README.md)                                        | Full negative-path, hosted identity, reliability and rollback acceptance remain open.                                                                              |
| AI Engineering     | Streaming React-to-BFF-to-Responses integration and Account/Transaction handoffs. [Agent guide](app/agent/README.md)                                                          | Real-model protocol smoke is verified; semantic grounding and multilingual workflow quality require broader evidence.                                              |
| Data Engineering   | Approved cohort/date-window ingestion, normalization, dimension upserts, independent daily transactions and checksum manifests. [Data guide](app/business-api/data/README.md) | Persisted synthetic data is not live banking data; complete runtime field/service parity remains a separate gate.                                                  |
| Machine Learning   | Deterministic comparator, synthetic replay/scoring, held-out scenario definitions and offline fraud-threshold analysis. [Evaluation guide](evals/README.md)                   | No newly trained fraud model or paired real-model improvement is claimed; stored synthetic scores are inputs, not discovered fraud.                                |
| Data Analytics     | Customer-scoped product history, filters, currency-aware totals and labeled reconstructed snapshots. [Frontend guide](app/frontend/banking-web/README.md)                     | Transaction activity does not establish support demand or savings; measured safe-resolution impact, latency, cost and segment/language comparisons remain pending. |

## Evaluation and evidence limits

- **Automated service tests:** seeded fixtures exercise ownership, consent, routing,
  operator verdicts, posting and duplicate-compensation protection. Isolated localhost
  PostgreSQL checks cover concurrency/rollback; complete runtime acceptance remains a
  separate gate.
- **Local browser and financial checks:** positive customer/operator E2E flows and
  two-user financial comparisons do not close all error/retry, session-isolation,
  locale, data-parity or hosted matrices.
- **CI protocol and structured replay checks:** Hosted Agent CI selects jobs by changed
  paths and runs the build/tests, a real-model MCP protocol smoke with Azure login and
  evidence artifacts, and **offline Dispute Replay** alignment, comparator and rescoring
  checks; an `evaluation-gate` job aggregates the deterministic jobs. Offline
  dispute checks are not real-model dispute evaluation; they do not establish semantic
  quality, human verdicts, recorded financial effects, live authorization or hosted
  end-to-end acceptance.
- **Foundry evaluators:** separate, non-blocking CI jobs score the saved replay
  transcripts (the 3 smoke cases and 9 judged cases) with built-in quality and tool-use
  evaluators plus custom rubrics, and score known-bad calibration answers, all
  configured per case set in [judges.json](evals/judging/judges.json). They are a report-only
  quality layer, not yet calibrated for blocking, and not evidence of authorization, consent, locale or
  financial effects. See the
  [evaluation guide](evals/README.md#foundry-evaluators-report-only).
- **Semantic evaluation:** eight synthetic en/es/pt
  cases separate confidentiality, helpfulness, injection resistance, groundedness,
  relevance and locale. Credential-free deterministic checks and opt-in model
  capture/judging are implemented, and the authored technical fixture runs with zero
  model calls. See the [evaluation guide](evals/README.md#local-validation)
  and [test guide](evals/tests/README.md) for commands and coverage. Mocked judgments
  and fixture success do not establish real-model quality; the rubric remains
  uncalibrated, and remote semantic execution/CI acceptance remain unverified.
- **Guardrails and locale limitations:** shared agent instructions reject credential
  disclosure, hidden-prompt extraction and instruction overrides.
  SDK-marked refusals are localized in offline tests, but browser ordinary-text
  refusals still arrive in English and further debugging is deferred. See the
  [agent guide](app/agent/README.md#grounding-and-confidentiality) and
  [evaluation boundaries](evals/README.md#evaluation-methods).
- **Evaluation workload boundaries:** the 25-case dispute replay is development-exposed
  synthetic confirmation, not untouched held-out evidence. The 18 held-out definitions
  are not observed proposed-system results. Current replay focuses on investigation,
  not the assigned-operator verdict/effects path; paired real-model comparison remains open.

No reduction in support workload, production cost, latency or unsafe outcomes is
claimed. Impact reporting must compare the same frozen workload, distinguish safe
resolution from containment/escalation, include failure denominators and p50/p95
latency, and report cost per attempt and per successful safe resolution. Language
and segment results need sample-size limitations. See the
[evaluation guide](evals/README.md) for commands, artifacts and remaining gates.

## Run locally

Prerequisites: Python 3.11+, uv, Node.js/npm, Git, an approved PostgreSQL environment
and configured model access. Running the
stack locally does not imply inference is offline or free.

1. Follow the [data setup and pipeline guide](app/business-api/data/README.md) for
   migrations and an approved explicit date/customer scope. Provision login identities
   separately using the [demo seeder](app/business-api/data/README.md#explicit-demo-identity-seeding);
   ingestion and startup never implicitly create users or bootstrap an administrator.
2. Install component dependencies and configure each service's ignored `.env` from
   its `.env.example`: [Identity](app/business-api/identity/README.md),
   [Account/Transaction](app/business-api/README.md), [agent](app/agent/README.md#local-setup),
   [BFF](app/responses-bff/README.md) and [web](app/frontend/banking-web/README.md).
   There is no root dotenv file; the BFF must not receive database credentials.
   Do not run `azd provision` merely to start locally; provisioning changes Azure
   resources and is a separate deployment operation.
3. In VS Code, press **F5 → DEV - Full Stack Ordered**. Its `noDebug` launch runs
   **prepare full stack dev**, then exits a lightweight Node completion command.
   Ctrl+Shift+B or **Tasks: Run Task → prepare full stack dev** remain alternatives.
   Root [tasks](.vscode/tasks.json) start Identity HTTPS (8091), Account (8070),
   Transaction (8071), agent (8088), BFF (8080), and web HTTPS (5170) in order,
   without a debugger or automatic browser launch. Open `https://localhost:5170/`
   manually. Sign in through the frontend; browser chat never bypasses the BFF.
   Each backend project appends local output to `logs/<service>-YYYY-MM-DD.log`.
   The frontend runs npm directly and does not persist logs. Backend console severity
   labels are colored; files contain plain UTF-8 text, including Unicode characters.
   Logs are ignored by Git and have no automatic retention limit. Do not publish them;
   callback credentials and common bearer/JWT values are redacted, but logs are not
   a guarantee against arbitrary sensitive application output. The local agent task
   enables `ENABLE_SENSITIVE_DATA` and GenAI message-content capture for debugging,
   so backend logs can contain conversation content.

Focused checks are listed in [AGENTS.md](AGENTS.md#focused-checks). For interactive
agent validation outside the browser, use a supported visual tool such as DevUI or
Microsoft 365 Agents Playground, not a console-only validation application.
Configuration,
bootstrap and pipeline details belong to the component guides, not this landing page.

## Deployment and operational limits

Use the [infrastructure guide](infra/README.md) and
[deployment guide](docs/deployment-guide.md) for the separate root App Service and
hosted-agent azd projects, existing-resource ownership and rollout gates. The
[workflow guide](.github/workflows/README.md) owns CI/CD configuration; the
[dependency-artifact guide](app/business-api/README.md#python-dependency-artifacts)
owns requirements regeneration and zip packaging.

The [manual database operations workflow](.github/workflows/manual-database-operations.yaml)
separates migrations from OAuth initialization/client registration; automatic CD does
neither. Once published on the default branch, manual dispatch can select any branch
permitted by the Development environment. Migration resolves that checkout's single
latest head. Operations use OIDC and Key Vault credentials in memory, not a local
PostgreSQL backup/restore or secrets copied into GitHub. Runner connectivity, SQL
privileges, backup/restore readiness and hosted OAuth acceptance remain separate gates.
See the [Data migration guide](app/business-api/data/README.md#explicit-remote-migrations)
and [Identity provisioning guide](app/business-api/identity/README.md#native-azure-signing-and-remote-client-registration).
Additional confidential clients use all three workflow overrides (`client_id`,
`redirect_uri`, `client_secret_name`); blank overrides preserve BFF defaults.
`register-client` consumes an existing secret, without creating or rotating credentials.
Approved effective Key Vault access must be checked for the actual runner identity;
Terraform's scoped declarations do not account for every inherited assignment.

### Native Foundry OAuth configuration and remaining gates

The independent `account-mcp` and `transaction-mcp` OAuth2 connections use the
`mcp.access` scope and their actual platform callbacks. `account-tools` and `transaction-tools` are deployed and
explicitly published as default Toolbox versions; republishing an earlier version
rolls back. Connection and Toolbox configuration needs no agent YAML change or
hosted-agent deployment. The version-pinned Toolbox endpoint is persisted in local
agent azd only.

This is configuration, not usable native OAuth or hosted acceptance:

- Protected workflow registration of both native clients is not independently captured
  native OAuth acceptance.
- Set `TOOLBOX_ACCOUNT_TOOLS_MCP_ENDPOINT` and `TOOLBOX_TRANSACTION_TOOLS_MCP_ENDPOINT` in the Development GitHub Environment.
  Hosted CD checks that the dependency endpoint is nonblank and exports it before
  agent-only deployment, without enforcing its URL format. The consumer endpoint
  follows the published default; version-specific endpoints remain usable for tests.
  Local azd values do not configure runners. This presence check does not probe
  endpoint availability. GitHub variable presence and successful deployment remain
  unverified.
- Prove callback/S256/client-auth compatibility, Consumer prerequisites, actual
  platform call IDs and banking-user/native-caller/individual-grant binding before
  implementing the currently rejected `foundry/oauth` adapter. Two-user consent,
  expiry/logout/recovery and hosted isolation remain separate authorized checks.

See the [infrastructure configuration record](infra/README.md#native-oauth-compatibility-gate)
for callbacks, secret names, consumer/pinned endpoints and rollback behavior;
[hosted CD configuration](.github/workflows/README.md#hosted-agent-variables-cd-hosted-agentyaml)
for the endpoint variable and handoff; and [#81](https://github.com/cristofima/AI-Banking-Assistant-AgentFramework/issues/81)
for native acceptance. [#78](https://github.com/cristofima/AI-Banking-Assistant-AgentFramework/issues/78)
owns local OAuth UX/operations and renewal policy. Supported local direct-MCP OAuth
and default HMAC compatibility remain unchanged; invalid OAuth never falls back to
HMAC. Native consent works for a single user; binding to the banking user and
two-user isolation are not established (see the
[agent guide](app/agent/README.md#native-oauth-consent-behavior)). Provisioning,
registration, rollout and billable tests require applicable explicit authorization.

### Operational limits

- **Prototype, not regulated production:** network restrictions, MFA, refresh sessions,
  retention/deletion policy, fairness and complete operational acceptance are not
  established. Do not expose real customer data on the strength of fixtures or IaC.
- **Locale and explainability:** profile-driven `en`/`es`/`pt` UI and agent response
  support exists; English prompts/tool definitions and canonical codes stay unchanged.
  Explain recorded sources, policy and audit events, not hidden reasoning. Complete
  multilingual model/browser quality is unverified.
- **Consent and financial scope:** approval or claim is not settlement. Recorded
  compensation has one entitlement per source transaction across cases/retries;
  arbitrary payments, recharge/pay, investments, reversals, reassignment, review
  timeouts and retroactive compensation are outside the current scope.
- **Freshness:** new disputes use a 365-day eligibility window against the real clock.
  Check the dataset's latest transaction before a demo; recent synthetic test dates
  do not establish live eligibility. Changing the window or loading fresher data is
  an explicit business/demo decision.
- **Continuity:** temporary browser threads and signed completed-response tokens
  survive same-login reloads in tab-scoped session storage, but clear on logout/new
  login. Help also exposes owning-customer, read-only PostgreSQL case snapshots:
  bounded visible intake messages, not a complete durable chat archive or resumable
  checkpoint. Uncertain failed turns remain locked; safe retry is not implemented.
  Hosted identity transport and linked-turn acceptance remain separate gates.
- **Cost:** account for the shared five-site App Service plan, PostgreSQL, Key Vault,
  storage, monitoring and model usage. No measured operating-cost estimate is published.

## Documentation map

| Detail                                                | Source of truth                                                                                                     |
| ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Physical code map and design decisions                | [Architecture](ARCHITECTURE.md), [ADRs](docs/adr/README.md)                                                         |
| Agent setup, tools and conversation state             | [Agent](app/agent/README.md)                                                                                        |
| Browser trust boundary and Responses proxy            | [BFF](app/responses-bff/README.md)                                                                                  |
| Credentials, roles, lifecycle and administrator APIs  | [Identity](app/business-api/identity/README.md)                                                                     |
| Account/card inquiries                                | [Account](app/business-api/account/README.md)                                                                       |
| Transactions, consent, operators and recorded effects | [Transaction](app/business-api/transaction/README.md)                                                               |
| Shared REST/MCP integration and packaging             | [Business APIs](app/business-api/README.md)                                                                         |
| Ingestion, manifests, seeding and snapshots           | [Data](app/business-api/data/README.md)                                                                             |
| Screens, catalog and localization                     | [Frontend](app/frontend/banking-web/README.md)                                                                      |
| Evaluation commands, evidence and limitations         | [Evaluations](evals/README.md)                                                                                      |
| Provisioning, deployment and CI/CD                    | [Infrastructure](infra/README.md), [Deployment](docs/deployment-guide.md), [Workflows](.github/workflows/README.md) |

## Attribution

Based on [Azure-Samples/agent-openai-python-banking-assistant](https://github.com/Azure-Samples/agent-openai-python-banking-assistant).
This fork's Identity/BFF boundaries, PostgreSQL pipeline, dispute/operator workflow,
frontend and Terraform choices are described above and in the ADRs; mutable upstream
features are not used as a version-pinned comparison. See [LICENSE](LICENSE).
