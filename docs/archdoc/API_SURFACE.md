# AI Dash interfaces

- Review Scope: delta — Git audit storage and history-independent reports
- Doc Status: MAINTAINED
- Last Updated: 2026-11-29
- Updated By: Codex
- Source Repository: [ai-dash tree](https://github.com/stefanrossmeier/ai-dash/tree/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Revision: [ae485a3acac1729a8d1483d789202c7c55c91d2c](https://github.com/stefanrossmeier/ai-dash/commit/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Basis: CLI arguments and error handling, Pydantic/config schemas, storage projection, integration clients, workflow registration and tests.

Unless marked otherwise, implementation descriptions below are **verified** against
this revision. Source Revision identifies the inspected source snapshot, before
this documentation update. This is repository evidence, not a claim about live deployment.

The application exposes a CLI, versioned configuration,
private artifacts and integration clients. It does not serve an application HTTP API.

## CLI

The `ai-dash` entry point is `ai_dash.cli:main`. Output is JSON on stdout; preview
also renders messages to stderr. Configuration/runtime errors return exit code 1.

| Command | Effect |
| --- | --- |
| `validate` | Validate source/report configuration and print counts; no source requests |
| `collect --report ID` | Retrieve and push sources/coverage; no model inference or delivery |
| `preview --report ID` | Build/render and push preview diagnostics; no delivery; inference can cost money |
| `run --report ID` | Lock state, collect/build, persist, then deliver; inference can cost money |
| `status` | Inspect latest persisted selection/delivery outcomes, report warnings and edition/outbox counts |
| `check-telegram` | Check bot, channel and posting permission without sending |
| `resolve-delivery --run-id ID --part N --resolution sent\|pending` | Resolve a still-`sending` entry; `pending` can also re-queue a `discarded_uncertain` part and immediately flush only that part |

Common options: `--config`, `--reports`, `--prompt`, `--data-dir`, `--gateway-url`,
`--storage-config`, `--output`, `--no-x` and `--example`. `--run-id` identifies a delivery-resolution
record; inference identity is supplied through `AI_DASH_RUN_ID` or Windmill job
environment, not that flag. `--example` can send an otherwise quiet report when
used with `run`.

`resolve-delivery --resolution pending` requires the Telegram token and explicitly
re-queues then flushes the named part. The delivery record retains an operator
action with its previous state and resolution. A `sent` part cannot be re-queued;
the command also retains the guard against a part still in `sending`. Inspect the
channel before retrying uncertain delivery. Fresh-only processing ignores old
delivery records, so this operator path is the only way to retry a discarded part.

Contract source: [src/ai_dash/cli.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/cli.py) and the entry point in
[pyproject.toml](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/pyproject.toml). Operator and Windmill are the CLI consumers;
local filesystem/OS permissions provide access control. There is no CLI login.
Argument parsing errors use argparse's exit code 2; caught runtime/configuration
errors use 1. The CLI is evolving alpha software, not a versioned RPC protocol.

### Status projection

`reports[report_id]` describes the **latest persisted edition**, including `run_id`,
`created_at`, `example`, `candidates`, `selected`, `health_warnings`,
`selection_outcome` (`selected` or `no_qualifying_stories`) and `delivery`:

- `outcome`: `acknowledged`, `partial`, `uncertain`, `pending`, `discarded`,
  `not_required` (quiet with no parts), or `missing` (selected but no parts).
- `parts`, `acknowledged`, `states`: total parts, acknowledged parts and outbox counts.

Uncertainty takes precedence over partial delivery. A sent empty/example notice
can be acknowledged while selection remains empty. Top-level `editions`, `outbox`
and `unresolved` remain available. The projection omits message bodies and channel
destinations, but health warnings/run identities are still operational diagnostics.
It does not report the latest attempted run when failure occurred before persistence.
Evidence/verification: [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py) and [tests/test_status.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_status.py).

## Configuration and secrets

`Source`, `Settings`, `Report` and `YouTubeChannel` are strict Pydantic models;
unknown configuration fields fail validation. Report source references and unique
IDs are checked. Slots use `HH:MM` in the configured timezone. Editorial report
windows follow their slots; the OpenRouter data report uses upstream snapshot
buckets instead. A report has no independent `freshness_hours` override.
Source-level settings still support a freshness value for direct internal collection.
Reports may set `require_dated_content`; when enabled, candidate admission requires
dated publisher content inside the report window and records evergreen/undated
rejections in the selection review. YouTube leaves this policy disabled and uses
its upload-date window.
`openrouter_rankings` is a deterministic `report_kind` with no configured source
IDs. It fetches the public daily and weekly rankings JSON endpoints and the public
model catalog, filters to the latest bucket's `standard` rows, and reports ten
models per period. Names resolve by exact permaslug, then dated `-MMDD` catalog
ID, then undated base ID; a missing or unavailable name falls back to the full
permaslug. Different permaslugs with the same name are disambiguated within each
period. Day/week endpoint failures fail the run rather than produce a partial
success. The source `date` strings are retained verbatim as snapshot labels.

`AI_DASH_HOME` locates checkout assets. `config/storage.yaml` configures the private
Git backing remote, branch, checkout path and SSH file references. Select a config
with `--storage-config` or `AI_DASH_STORAGE_CONFIG`; override its checkout path with
`--data-dir` or `AI_DASH_DATA_DIR`. The old `history_days` and `omit_delivered` fields
are removed and rejected. No report reads historical data or derives timing from Git.
Telegram and gateway credentials support private `_FILE` settings; direct token
environment values are also supported by the CLI/client. Reddit uses three
private regular files and checks permissions, symlinks and length. Prefer files
over shell history, command arguments or copied runtime configuration.

## Gateway and orchestration

The client uses authenticated `POST /v1/chat` and, after a lost response,
`GET /v1/requests/{id}?format=dashboard`. Each payload includes durable run identity;
the canonical payload hash forms its `Idempotency-Key`. Successful content must be
an object. HTTP errors report status/request identity without raw upstream text.
Only recognized input-limit error codes permit safe splitting.

Default standalone gateway URL: `http://127.0.0.1:18182`. The worker uses its owned
internal DNS URL and mounted project bearer. `/ready` and `/v1/usage` belong to the
gateway, not this application. Model aliases and provider policies are external.

Windmill runs `f/ai_dash/run_digest` with positional `report` and `example` inputs.
Generated flows and schedules use the `aidash` worker tag and prevent overlap per
flow. The application lock also serializes reports sharing a state directory.
Registration only upserts the application namespace and preserves enablement.

## Artifacts and delivery

`Artifact` schema version 1 includes report/run identity and kind, creation/window
times, stories, candidates, coverage, traces, stats, selection logs, health warnings
and optional report-specific `report_data`. Fields are strict; old artifacts remain
readable through defaults for added fields.
Coverage distinguishes ok, empty, unavailable, undated, manual, disabled and
search-required states. Timestamp basis separates publication, submission,
curation, repository updates and external data snapshots. Items can retain a `linked_url` for primary
article hydration while their canonical Reddit discussion URL and submission
timestamp remain unchanged.

JSON delivery states include `pending`, `sending`, `sent`, `discarded` and
`discarded_uncertain`. Artifact JSON does not include the destination, but delivery
records do; keep the entire backing repository private. Each state change is
committed and pushed. Reports use only the outbox created in the current run. Gateway metadata and
source excerpts are also operational data, not automatically sanitized exports.

Presentation uses plain text, disables link previews and splits at story
boundaries below Telegram's UTF-16 budget. Source titles/post previews retain up
to 1,000 characters, including a trailing `...` when locally shortened. Complete
shorter text has no added ellipsis. Model-backed stories separate the original
text from a labeled `AI summary:` paragraph. Telegram retries explicit 429 rejection
within bounds and retries only pre-send connect/pool-acquisition failures; failures
after a request may have been sent remain uncertain and are not blindly retried.
Bot API URLs contain the bot token and must never be copied into logs or public
evidence.

## Contract evidence and compatibility gaps

Canonical schemas are [src/ai_dash/models.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/models.py) and [src/ai_dash/reports.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/reports.py);
there is no separate OpenAPI specification because the application serves no HTTP API.
[src/ai_dash/gateway.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/gateway.py) and [tests/test_gateway_client.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_gateway_client.py)
cover the owned gateway client; [src/ai_dash/reddit.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/reddit.py) and [tests/test_reddit.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_reddit.py)
cover Reddit credential/listing contracts. [src/ai_dash/presentation.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/presentation.py)
and [src/ai_dash/delivery.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/delivery.py) own Telegram rendering/transport,
with acknowledgement/failure regressions in [tests/test_pipeline.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_pipeline.py).
Windmill inputs and registration are defined in
[workflows/windmill/f/ai_dash/run_digest.sh](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/workflows/windmill/f/ai_dash/run_digest.sh) and [scripts/register-windmill.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/register-windmill.py).

Artifact `schema_version` currently defaults to 1; defaults support some older
records, but this is not a general migration or future-version rejection scheme.
**Missing:** a formal schema migration/deprecation policy. There is no declared
stable library extension API, event bus or independently versioned inbound service
contract. External gateway/provider schemas and policy are owned elsewhere.

`ai-dash status` is a read-only inspection of the Git checkout's audit JSON. It does
not fetch/push, require SSH credentials, acquire the report-writer lock, or change
state. It remains available during an active report run. Missing or malformed
audit data fails the check instead of pretending the store is healthy. Health
monitors should evaluate the latest delivery per report (`reports`), alongside
Windmill's latest completed flow results, rather than treating all historical
`outbox`/`unresolved` totals as a delivery backlog. Reports never read this projection.

### Selection reviews

`review --report ID [--run-id RUN_ID] [--format json|markdown]` projects the latest
matching immutable report artifact without Git/network calls, credentials, state
writes or the writer lock. `--output` can export the projection. New report artifacts
include `review_items` (window-eligible candidates before hydration) and
`selection_policy` (policy ID, exact prompt/hash, effective thresholds and weights).
Ranking events include their exact `model_input` and rationale. Legacy artifacts
remain readable; unavailable provenance is explicitly labeled as not recorded.

`ranking_policy` selects `ai-impact-v2` (default) or `research-discovery-v1`.
`ranking_excerpt_chars` can be overridden per report. Research uses 50% reading
priority, 20% practical impact, 10% novelty, and 20% evidence quality, with independent
configured floors and the existing duplicate/paper/story caps. Other reports retain
their previous policy. GitHub hydration prefers README content over page chrome.

`reviews/ID/RUN.md` and `.json`, plus `latest` copies, are committed and pushed with
the artifact before delivery. Previews use `reviews/ID/previews/` and cannot replace
a report's latest review. Reviews distinguish final selection from freshness-policy rejection,
evidence/date failures, duplicate events, paper caps and story caps. Each considered
unique in-window candidate appears once; raw source collections remain in
`collections/`. A selection review does not establish Telegram delivery.
Deterministic data reports include their source snapshot payload in `report_data`
and the matching JSON/Markdown review, preserving the upstream date independently
of the local artifact and delivery timestamps.
