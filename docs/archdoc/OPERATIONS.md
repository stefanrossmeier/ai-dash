# AI Dash operations

- Review Scope: delta — Git audit storage and history-independent reports
- Doc Status: MAINTAINED
- Last Updated: 2026-11-29
- Updated By: Codex
- Source Repository: [ai-dash tree](https://github.com/stefanrossmeier/ai-dash/tree/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Revision: [ae485a3acac1729a8d1483d789202c7c55c91d2c](https://github.com/stefanrossmeier/ai-dash/commit/ae485a3acac1729a8d1483d789202c7c55c91d2c)
- Source Basis: runtime/Compose configuration, deploy/register/smoke scripts, CLI, persistence, cadence and failure regressions.

Unless marked otherwise, implementation descriptions below are **verified** against
this revision. Source Revision identifies the inspected source snapshot, before
this documentation update. This is repository evidence, not a claim about live deployment.

Use [deployment](../DEPLOYMENT.md) for prerequisites,
network/secret inputs and gateway provisioning. No other application's checkout,
runtime, credentials or operator profile is required.

## Setup and routine checks

Gateway release update: `deploy/llm-gateway-release.json` records the reviewed
version, release URL and exact manifest hash used by deployment and smoke checks.
The application retains its HTTP model alias contract; provider configuration is
owned by its independent gateway. The smoke script verifies the pinned version
through authenticated `/ready`. See [deployment](../DEPLOYMENT.md) for upgrades.

```sh
uv sync --frozen --no-editable
./scripts/check.sh
```

The offline gate checks source, tests, configuration, generated workflows and
package builds. CI additionally scans full available Git history and the checkout
for credentials. A successful scan is scoped evidence, not a guarantee that an
account or runtime has never been compromised.

The Compose application comprises PostgreSQL, a loopback-bound Windmill server,
an orchestration worker and an application worker. The authenticated gateway is
deployed independently and joined through the explicitly owned internal network.
The current worker image runs as root; use only trusted operator-managed jobs.
The default Compose mounts require the independent Telegram and Reddit files.

`scripts/init-runtime.py` creates private runtime configuration only when absent.
Existing secrets and state are preserved. `scripts/deploy-vps.sh` builds the worker,
starts/waits for the stack, bootstraps Windmill and registers workflow definitions.
It preserves existing schedule enablement; new schedules remain disabled.

After bot/channel and authenticated gateway checks, enable the intended schedules
with `scripts/register-windmill.py --enable` or `--enable-report ID`. Selective
pauses use `--disable-report ID`. Registration uses only the owned runtime profile.
Schedule edits belong in report config followed by workflow regeneration.

## Configuration and execution modes

| Input | Source and purpose |
| --- | --- |
| `AI_DASH_HOME`, `AI_DASH_DATA_DIR` | Checkout assets and private state roots; CLI defaults to `.` and `./var` |
| `AI_DASH_GATEWAY_URL`, `AI_DASH_GATEWAY_TOKEN_FILE`, `AI_DASH_RUN_ID` | Owned gateway, bearer file and stable manual inference identity |
| `AI_DASH_TELEGRAM_TOKEN_FILE`, `AI_DASH_TELEGRAM_CHAT_ID_FILE` | Independent bot and destination; required for run/check |
| `AI_DASH_REDDIT_CLIENT_ID_FILE`, `AI_DASH_REDDIT_CLIENT_SECRET_FILE`, `AI_DASH_REDDIT_USER_AGENT_FILE` | Private credentials/contact configuration for Reddit collection |
| `AI_DASH_RUNTIME`, `AI_DASH_SOURCE`, `AI_DASH_DATA_SOURCE`, `AI_DASH_SECRETS_SOURCE` | Deployment script inputs; separate checkout/runtime/data/secret paths |
| `AI_DASH_GATEWAY_NETWORK`, `AI_DASH_GATEWAY_TOKEN_SOURCE`, `WM_IMAGE`, `WM_WORKER_IMAGE` | Compose gateway boundary, private token mount and upstream base |

`validate` and the offline gate need no service; `collect` needs source networking;
model-backed `preview` needs authenticated inference; `run` additionally needs
private state and Telegram. Windmill supplies run identity for scheduled jobs.
Names/defaults are verified in [src/ai_dash/cli.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/cli.py),
[src/ai_dash/gateway.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/gateway.py), [scripts/deploy-vps.sh](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/deploy-vps.sh)
and [deploy/compose.ai-dash.yaml](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/deploy/compose.ai-dash.yaml). See [interfaces](API_SURFACE.md)
for credential validation and side effects. Do not paste values into diagnostics.

## Retrieval windows

The configured timezone is Europe/Berlin. Each report uses the interval between
its last two scheduled slots, plus one hour for a once-daily report or two hours
for more frequent reports. UTC elapsed time accounts for daylight-saving changes.
Delayed manual runs use the most recent scheduled interval, not a multi-day backlog.

| Report | Normal window by slot |
| --- | --- |
| Company | 16 hours at 07:30; 12 hours at 17:30 |
| Blogs / research / YouTube | 25 hours; 24 or 26 across a one-hour DST transition |
| X | 14 hours at 07:45; 6 at 11:45; 10 at 19:45 |
| Reddit | 16 hours at 08:30; 12 at 18:30 |
| Tech press | 16 hours at 09:15; 12 at 19:15 |
| OpenRouter rankings | Uses the latest day/week API snapshots; no cadence-derived source window |

Editorial reports evaluate their configured window independently of stored editions.
Eligible items can repeat across overlapping editions. Feed length and publisher availability can
still cause missed items; windows do not create a durable discovery queue.
OpenRouter includes the upstream snapshot date/time in the delivered report so
its data timestamp is distinct from the local delivery time.
Its configured 19:45 slot currently coincides with `x_major`'s 19:45 slot; the
application lock serializes the jobs, so completion can be delayed if the X run
is still active.

## Health and diagnostics

Run `scripts/smoke-test.sh` on the host. It checks the source revision, workers,
database, Windmill, authenticated gateway readiness, schedules, state readability
and recorded infrastructure errors. It also checks each worker's cgroup PID
usage and zombie count, failing above 80% or 50 zombies, or if PID data cannot
be inspected. Both workers use an init process and a 1024 PID limit. The check
is operator-run, not an automatic alert. The gateway token is read in the worker,
where its permissions apply. This makes no paid inference or Telegram send.

To apply worker-only Compose changes from the reviewed checkout without changing
Windmill schedules or workspace definitions, wait for active jobs to finish and run:

```sh
docker compose --project-name ai-dash --project-directory "$PWD" \
  --env-file "${AI_DASH_RUNTIME:-/var/code/ai-dash-runtime}/.env" \
  -f deploy/compose.ai-dash.yaml up -d --no-deps --no-build --force-recreate \
  windmill_worker windmill_worker_aidash
```

Run this from the checkout using the deployment's usual environment overrides.
It recreates both workers and interrupts any jobs still running; it does not
rebuild images, register workflows, or restart the database or server.

`ai-dash check-telegram` checks permissions without posting. `ai-dash status`
reports latest persisted selection and delivery outcomes, part acknowledgements,
report warnings and outbox counts. The smoke check prints per-report outcomes as
`INFO`, separately from infrastructure pass/fail. `no_qualifying_stories` warrants
inspection when unexpected; a quiet edition has no Telegram part (`not_required`),
while its persisted selection review records dated-content rejections. `acknowledged`
is an API receipt, not a client notification. Private collection checkpoints retain
failure evidence even before an artifact is persisted. Inspect
Windmill failures as well: a failed run may have no new persisted edition.

The smoke checker currently assumes every registered application schedule should
be enabled; intentionally paused schedules require interpretation. Readiness is
not evidence of current model answer quality, source completeness or Telegram
client notifications. No dedicated operator alert destination is built in.

## Recovery and backups

Back up the source revision, private Git backing repository, runtime secrets/profile,
owned Windmill PostgreSQL database and gateway state using its supported procedure.
The backing repository contains channel destinations and message bodies. Keep it
private and use its own repository-scoped deploy key. It is the sole report-data
store; no application SQLite database or legacy X cache/budget remains. See the
[Git deployment procedure](../DEPLOYMENT.md#git-backing-repository).

Fresh runs ignore all old delivery records and never replay buffered news. Caught
failures record discarded parts; hard crashes retain pending/uncertain receipts
for operator inspection. Telegram retries only connect and pool-acquisition
failures, which establish that the request could not have been accepted.
Read/write timeouts and protocol/transport failures after sending may have reached
Telegram; they remain `sending` or `discarded_uncertain` and are never
automatically resent. Inspect the channel before resolving uncertainty.

For an explicitly inspected lost part, use
`ai-dash resolve-delivery --run-id RUN_ID --part N --resolution pending`. This
operator action accepts a `discarded_uncertain` part, records its prior state and
the re-queue action in the delivery audit JSON, then sends only that named part.
The command requires the Telegram token. It refuses already-`sent` parts, and the
normal `sending` guard remains in force. `--resolution sent` records operator
confirmation for a still-`sending` part without sending again. No receipt,
artifact date or Git commit affects report content, cadence or lookback.

Reuse the logical inference run/request ID after interruption. Recover retained
results and inspect gateway usage/exposure before considering another request.
Explicit pre-dispatch input limits can split ranking/summary batches; unrelated
errors and unknown outcomes do not take that path. Never clear private ledgers,
gateway accounting to regain allowance.

For upgrades, verify a clean checkout, record the prior commit, back up state,
deploy a reviewed commit and compare installed source, schedule states, readiness
and backing-repository synchronization. A fleet backup/restore drill and service-level objectives
remain operator work; this repository does not automate them end to end.

Use the current public repository directly for development and deployment.
Do not merge or push history from the frozen private archive into it; see the
[history sanitization record](../HISTORY_SANITIZATION.md).

## Evidence, release checks and unresolved work

Build evidence: [scripts/check.sh](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/check.sh), [scripts/check-distributions.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/check-distributions.py)
and [deploy/windmill-worker.Dockerfile](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/deploy/windmill-worker.Dockerfile). The Docker build copies
both license files required by package metadata before installing the application.
A wheel alone omits policy/assets/workflows needed for full deployment.

Runtime evidence: [scripts/init-runtime.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/init-runtime.py), [scripts/deploy-vps.sh](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/deploy-vps.sh), [scripts/register-windmill.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/register-windmill.py) and [scripts/smoke-test.sh](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/scripts/smoke-test.sh).
Selection checkpoints and artifacts are written by [src/ai_dash/pipeline.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/pipeline.py);
Git audit and delivery states are owned by [src/ai_dash/storage.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/src/ai_dash/storage.py).
Cadence/DST behavior is covered in [tests/test_cadence.py](https://github.com/stefanrossmeier/ai-dash/blob/ae485a3acac1729a8d1483d789202c7c55c91d2c/tests/test_cadence.py).

A total source outage fails before ranking; inspect coverage/checkpoints and repair
access rather than weaken dates or generate invented news. A gateway outage or
unknown response requires request recovery with the same identity; readiness alone
does not prove remaining allowance or model quality. A Telegram failure can be
uncertain even when the next infrastructure check passes; inspect channel and
edition/outbox evidence before interpreting recovery.

**Missing:** automated complete restore verification, service-level objectives and
a separate built-in operator alert destination. **Unresolved:** the default root
worker, inherited image advisories and permitted upstream image modification/
distribution route. The [publication review](../PUBLICATION.md) scopes that evidence;
a successful deployment does not establish image-release approval. This document
records repository procedures, not the result of a particular live deployment.

`ai-dash status` is a read-only inspection of the Git checkout's audit JSON. It does
not fetch/push, require SSH credentials, acquire the report-writer lock, or change
state. It remains available during an active report run. Missing or malformed
audit data fails the check instead of pretending the store is healthy. Health
monitors should evaluate the latest delivery per report (`reports`), alongside
Windmill's latest completed flow results, rather than treating all historical
`outbox`/`unresolved` totals as a delivery backlog. Reports never read this projection.

### Investigate why a story was selected or rejected

Open `reviews/REPORT/latest.md` in the private data repository; follow its JSON link
for scores, failed gates, model rationale, exact evidence, prompt and effective
policy. Immutable reviews use the run ID; preview reviews are under `previews/`.
For an older report without generated review files, run:

```sh
docker exec ai-dash-windmill_worker_aidash-1 /opt/ai-dash/.venv/bin/ai-dash \
  review --report research_oss --run-id RUN_ID --format markdown
```

This inspects an existing artifact without source requests, inference or delivery.
Use `status` for delivery acknowledgements. Future research ranking uses the
research-discovery policy; do not infer a new release date from repository activity.

## Daily dependency and image review

See [security review](../SECURITY_REVIEW.md) for daily GitHub Actions scheduling,
static locked-wheel checks, candidate worker image scans, evidence and limitations.
These jobs are independent of Windmill, private runtime state and model inference.

The application worker now has a separately pinned `WM_WORKER_IMAGE` base (default
Windmill 1.899.0); server/general-worker `WM_IMAGE` no longer overrides it implicitly.
It supports the application's shell/Python jobs and omits unused AWS, Kubernetes,
crane/npm tools and upstream example caches. See [security review](../SECURITY_REVIEW.md)
for the fixable High/Critical policy and unresolved upstream findings.
