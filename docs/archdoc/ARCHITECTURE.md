# AI Dash architecture

- Review Scope: delta — Git audit storage and history-independent reports
- Doc Status: MAINTAINED
- Last Updated: 2026-11-29
- Updated By: Codex
- Source Repository: [ai-dash tree](https://github.com/stefanrossmeier/ai-dash/tree/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Revision: [ae485a3acac1729a8d1483d789202c7c55c91d2c](https://github.com/stefanrossmeier/ai-dash/commit/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Basis: instruction and contribution requirements, domain/CLI/pipeline modules, adapters, storage, deployment and boundary regressions.

Unless marked otherwise, implementation descriptions below are **verified** against
this revision. Source Revision identifies the inspected source snapshot, before
this documentation update. This is repository evidence, not a claim about live deployment.

AI Dash owns AI-news acquisition, editorial selection,
private report artifacts and Telegram delivery. Windmill schedules and executes
jobs. A separately deployed project-owned LLM Gateway owns provider execution,
credentials, accounting and recovery. There is no application web dashboard or
inbound application API.

## Context and system boundary

| External actor/system | Relationship and protocol |
| --- | --- |
| Operator | Configures policy and private runtime; invokes the CLI or deploys workflows |
| Windmill | Executes application commands via scheduled jobs; owns orchestration state |
| Public publishers, Nitter, YouTube, code/model hubs, OpenRouter | HTTP(S) feed/API/article inputs; publishers remain authoritative for their content |
| Reddit | Fixed OAuth/token and listing API over HTTPS using private application credentials |
| Owned LLM Gateway | Authenticated HTTP chat/recovery; owns provider execution, keys and accounting |
| Telegram and readers | Bot API over HTTPS; acknowledged parts are the application's delivery evidence |

Internal collection, editorial selection, artifact/outbox persistence and Telegram
transport belong to AI Dash. Windmill and the gateway have independent lifecycles;
ordinary Python packages are in-process dependencies, not external services.
Evidence: [src/ai_dash/cli.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/cli.py), [src/ai_dash/retrieval.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/retrieval.py), [src/ai_dash/reddit.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/reddit.py), [src/ai_dash/gateway.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/gateway.py), [src/ai_dash/delivery.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/delivery.py), [deploy/compose.ai-dash.yaml](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/deploy/compose.ai-dash.yaml).

## Drivers, constraints and strategy

Explicit current requirements in [AGENTS.md](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/AGENTS.md) and
[CONTRIBUTING.md](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/CONTRIBUTING.md) include runtime independence, private credentials,
inspectable source evidence, persistence before delivery and retaining accounting
history. These drive separate service ownership, structured records and a durable
outbox. They do not establish an availability or factual-accuracy guarantee.

Hard implementation constraints are Python 3.12+, POSIX file locking, a single
shared Git backing checkout, Telegram message size/acknowledgement semantics,
Windmill's job environment and a separately authenticated gateway. See
[pyproject.toml](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/pyproject.toml), [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py) and
[src/ai_dash/presentation.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/presentation.py). Component licensing is a separate
constraint in [third-party notices](../../THIRD_PARTY_NOTICES.md).

The solution strategy is a CLI-composed pipeline with bounded acquisition,
evidence enrichment, model decisions constrained by deterministic policy, then
immutable artifacts and an outbox. This describes implementation; **missing:**
accepted ADRs establishing historical rationale for the technology choices.


## Building blocks, dependency direction and interactions

`cli.py` validates source/report configuration and composes adapters. `reports.py`
selects each report's sources and policies; `cadence.py` derives the preceding
scheduled interval plus overlap in its configured timezone. Collection produces
strict `Item` and `Coverage` records. Article hydration enriches bounded evidence
and verifies linked publication dates without inventing missing dates. Reddit
retains authenticated discussion/crosspost text and hydrates external primary
links without changing the discussion identity or submission timestamp. Its own
editorial prompt admits worthwhile community discussion and attributed claims;
it does not require every post to independently establish a scientific result.

Model-backed reports deduplicate items within the configured window, require evidence, evaluate
bounded candidate batches, apply deterministic impact gates, consolidate events,
apply caps and summarize only finalists. Schema/ID checks reject missing or
invented candidate slots. The YouTube branch lists dated uploads newest first
without hydration or LLM inference. The OpenRouter report fetches day/week rankings
and a public model catalog, keeps the latest `standard` snapshot, and renders the
top ten per period without LLM inference. All reports ignore historical delivery
data.

Reports can enable one shared dated-content admission policy. It requires the
publisher's own date inside the report window, rejects evergreen landing/index
pages and does not treat an aggregator submission time as publication evidence.
Direct dated Reddit/X posts and YouTube uploads retain their native timestamp
rules. Rejections are retained in the selection audit before ranking.

`pipeline.run` holds an exclusive process lock, checks Telegram posting permission
and builds a fresh artifact. Persistence fsyncs immutable JSON and a new delivery
record, then commits and pushes to the configured private Git repository.
Delivery follows a successful push and reads only the new record. A failed send discards its unsent parts and
fails the run; the next run collects again. Date windows, scores, coverage,
selection reasons and model traces remain in private artifacts/checkpoints.

`cli` composes policy, gateway, Telegram and storage adapters; `pipeline` calls
collection, hydration, processing, presentation and storage. `processing` calls
ranking/gateway, while transport/storage modules do not import CLI composition.
Domain models are shared contracts. Source adapters return data rather than
sending messages; only the persisted outbox enters delivery. Evidence:
[src/ai_dash/cli.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/cli.py), [src/ai_dash/pipeline.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/pipeline.py), [src/ai_dash/processing.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/processing.py), [src/ai_dash/models.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/models.py).
Detailed contract ownership is in [interfaces](API_SURFACE.md); deployment and
recovery procedures belong to [operations](OPERATIONS.md).

## State and ownership

| State | Owner and invariant |
| --- | --- |
| Source/report/prompt files | Versioned application policy; no credential values |
| Git-backed JSON delivery records | Private audit state; push before send and after acknowledgement |
| JSON artifacts | Exclusive-create immutable output; never used as a public data feed automatically |
| Collection checkpoints | Replaceable private diagnostics, including failed selection evidence |
| Gateway receipts/ledger | Independent gateway deployment; never reset to regain allowance |
| Windmill database/volumes/profile | Application-owned scheduling and operation state |
| Telegram and Reddit credentials | Independent private file mounts; not provider credentials |

Publishers own source assertions; model outputs and collection caches are
transient inputs until captured in a private artifact/checkpoint. AI Dash owns
its selection and delivery records, not upstream facts. Gateway and Windmill state
are authoritative in their services, not reconstructible from the application
Git audit repository. State evidence: [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py),
[src/ai_dash/pipeline.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/pipeline.py) and [deploy/compose.ai-dash.yaml](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/deploy/compose.ai-dash.yaml).

Local commits can survive a failed remote push; a later sync pushes them without
replaying their reports. Git and Telegram are not a distributed transaction. The
lock and Git model support a single writer/instance. Divergent remote history
fails closed; it is never automatically merged or used to select report windows.

## Cross-cutting validation, trust and network boundaries

All external content and model output are untrusted data. Models return structured
decisions and text; they do not execute shell commands or acquire authority to
read credentials. Pydantic/slot checks constrain structure, while deterministic
policy constrains admission. These do not establish factual truth or immunity to
prompt injection that changes editorial judgment.

Public-source fetching pins checked global IPs and validates redirects, preserving
Host and TLS identity. It rejects credentials in fetch URLs, private/mixed DNS
answers, nonstandard ports and compressed response bodies; streaming bounds limit
source/article evidence. This transport carries no provider, Telegram or Reddit
credentials. Authenticated service clients retain fixed-service boundaries.
Telegram errors omit bot-token URLs, and HTTP client logs are reduced at the CLI.

Windmill runs the application worker as root in the current image. It mounts only
needed application state and secrets, but this is not a general sandbox for
untrusted jobs or multi-tenant use. The gateway is an independent service boundary;
separate upstream keys are needed for independent revocation/billing.

## Constraints and remaining risks

Nitter and public publishers can fail, truncate feeds, change layouts or serve
misleading material. Coverage records expose gaps; they do not prove exhaustive
collection. Ranking is subjective and does not independently fact-check sources.
There is no end-user UI, hosted multi-user service or built-in feedback loop.

Exactly-once Telegram delivery is impossible across a lost acknowledgement. An
uncertain send is retained as `discarded_uncertain`; some stories may already have
reached Telegram. A killed process can retain `sending` for operator inspection.
Stored editions never suppress stories or influence report timing. Git is an audit
sink; report inputs are live sources and versioned configuration.

Gateway recovery uses stable run/request identities. Only explicit pre-dispatch
input-limit rejection permits ranking/summary batch splitting. Unknown provider
outcomes retain their identity and are not treated as permission to spend again.

## Enforced invariants and remaining evidence gaps

| Current invariant | Concrete evidence |
| --- | --- |
| Reject unknown config/model fields and invented/missing ranking slots | [src/ai_dash/models.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/models.py); [tests/test_pipeline.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_pipeline.py) |
| Serialize shared-state runs; persist before sending; never replay old unsent news | [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py); [tests/test_fresh_delivery.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_fresh_delivery.py) |
| Pin checked public addresses, validate redirects and bound response bodies | [src/ai_dash/network.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/network.py); [tests/test_network_security.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_network_security.py) |
| Retain request identity after unknown inference outcomes; split only explicit pre-dispatch input limits | [src/ai_dash/gateway.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/gateway.py); [tests/test_input_limits.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_input_limits.py) |
| Keep selection and acknowledgement outcomes distinct | [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py); [tests/test_status.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_status.py) |

The [evolution guide](../EVOLUTION.md) identifies old defects and requirement
changes without recasting commits as accepted ADRs. **Missing:** an agreed service
level objective, systematic real-news ranking evaluation, a separate operator
alert route and an end-to-end restore drill. **Unresolved:** image advisory backlog,
non-root execution validation and upstream derived-image terms; see
[publication review](../PUBLICATION.md). Offline tests do not close those gaps.

### Research discovery and inspection

Research & Open Source has a dedicated discovery prompt and scoring policy. It
admits concrete useful specialist tools, model cards, experiments and engineering
findings without treating global impact or a verified new launch as prerequisites.
Repository activity remains labeled `repository_update`; author-reported benchmarks
remain attributed. Routine maintenance and empty/unsupported claims still face gates.
All report inputs continue to come from current sources and config.

GitHub evidence extraction prefers the README article rather than the larger page
container. The model's actual excerpts and decisions are retained with policy
provenance. `audit.py` builds an operator review of every considered unique item,
including hydration failures and post-ranking exclusions. Storage publishes JSON
and Markdown reviews to the private Git sink before delivery. Report generation
never reads these projections; operator `review` is read-only and supports legacy
artifacts with explicit missing provenance.
