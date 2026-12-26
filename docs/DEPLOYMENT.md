# Independent runtime

AI Dash retains its own Windmill/database/application state and LLM gateway
configuration, secrets and accounting. It does not depend on DailyDash.

## Prerequisites and configuration

Use a Linux host with Docker Compose and Python 3 with PyYAML available to the
host-side registration scripts. The application image installs its own frozen
Python dependencies. This is a repository deployment, not a standalone wheel
installation: source registries, prompt assets and workflow definitions are
required alongside the package.

Provision the project's own gateway using the
[LLM Gateway deployment documentation](https://github.com/stefanrossmeier/llm-gateway/blob/main/docs/OPERATIONS.md).
The reviewed gateway release is pinned in
[`deploy/llm-gateway-release.json`](../deploy/llm-gateway-release.json) to
`0.1.0a11`. Install its verified platform image by immutable identity. Provider
definitions and model alias files belong to this project's gateway deployment;
the application continues to call the configured `rank-cheap` model alias.
The smoke check requires authenticated readiness to report the pinned version.
Upgrade the gateway and its credential-free egress proxy together, preserving
the existing ledger, secrets, grants, aliases and schedule enablement.
It must expose the authenticated dashboard-compatible chat/recovery interfaces,
the `rank-cheap` alias and readiness for the `ai-dash` principal. Its internal DNS
name in the application network is `ai-dash-llm-gateway`. Provider keys and durable
accounting remain in that gateway's deployment.

Before running `scripts/deploy-vps.sh`, provision the independent Telegram secrets
and all three Reddit OAuth files described below. The current Compose template
binds the Reddit files unconditionally; missing files stop deployment even if the
Reddit report is disabled. File mounts fail rather than creating empty directories.

Set `AI_DASH_GATEWAY_NETWORK` to the gateway's owned internal client network and
`AI_DASH_GATEWAY_TOKEN_SOURCE` to its private bearer-token file. The network must
already exist. Default runtime/data paths are templates for a dedicated host;
override `AI_DASH_RUNTIME`, `AI_DASH_DATA_SOURCE`, `AI_DASH_SECRETS_SOURCE` and
`AI_DASH_SOURCE` when using different private locations. Do not commit the runtime
`.env` or operator profile. See [Telegram](TELEGRAM.md) for bot/channel provisioning.

## Inference and deployment

Inference uses the dedicated authenticated LLM gateway. Normal X retrieval uses
free Nitter RSS; ranking/consolidation still use paid chat inference. The copied
ranking gateway and dormant paid-X service have been retired. The paid-X removal
is a separate Git commit so its prior implementation remains discoverable.
The old application SQLite files, X budgets/caches and private data directories are
retired. The backing-store cutover starts fresh without importing existing data.
Gateway accounting and Windmill orchestration databases have independent lifecycles.

The worker uses `AI_DASH_GATEWAY_URL` and `AI_DASH_GATEWAY_TOKEN_FILE`. Standalone
CLI commands default to port 18182; override the URL as appropriate. There is no
legacy provider fallback. Provider keys belong only at the gateway boundary.

Scheduled jobs derive stable identity from `WM_ROOT_FLOW_JOB_ID`/`WM_JOB_ID`.
For manual runs set `AI_DASH_RUN_ID` to a new logical run ID and reuse it after
interruption. A transport failure queries the original request; it never starts
a fresh paid attempt automatically. Result recovery requires gateway result
retention. Inspect gateway `/v1/usage` with the project token for cost/exposure.

Deploy the application with `scripts/deploy-vps.sh`, preserving runtime secrets,
the configured Git backing checkout, schedule enablement and the Windmill database. Provision its gateway
independently from the reviewed release and attach the application worker to the
owned internal gateway network. Use authenticated readiness checks before enabling
jobs. Never run `down -v` or delete accounting state to regain allowance.

Every report derives its retrieval window from its own daily slots. Daily reports
use the preceding scheduled interval plus one hour (normally 25 hours); more
frequent reports use the preceding interval plus two hours. Uneven schedules and
daylight-saving changes use the actual preceding interval. X and YouTube use the
same policy. There is no multi-day catch-up window.

Each run reads only its newly created delivery record. Older unsent editions are
never replayed or consulted. A caught send failure records `discarded` or
`discarded_uncertain`; a killed process can leave `pending` or `sending` audit
records for operator inspection. A failed send marks the run failed for monitoring.
No report uses delivery history for selection, novelty, suppression or timing.

## Git backing repository

Configure `config/storage.yaml`: `remote_url`, `branch`, `path`, `deploy_key_file`,
and `known_hosts_file`. `--storage-config` or `AI_DASH_STORAGE_CONFIG` selects another
file; `--data-dir` or `AI_DASH_DATA_DIR` overrides the checkout path. The deployment
binds `AI_DASH_DATA_SOURCE` there and uses the same remote/branch configuration.
The configured instance uses the private `stefanrossmeier/ai-dash-data` repository.

Provision an SSH deploy key with write access to that repository only, as
`data_repo_deploy_key` in the ai-dash secrets directory. The deploy script installs
the pinned public GitHub host key from `deploy/github_known_hosts`, clones the
configured branch into an empty data path, and mounts both SSH files read-only
into the application worker. Override `AI_DASH_DATA_REPO_KEY_SOURCE` and
`AI_DASH_DATA_REPO_HOSTS_SOURCE` for other host locations. Host and container need
Git and OpenSSH; the worker image installs them. No other project credentials are used.

The data layout is `artifacts/YYYY/MM/DD/RUN.json` (immutable report),
`deliveries/RUN.json` (destination, message bodies and acknowledgement states),
`collections/` (raw collection and failure diagnostics), and `previews/` (manual
preview artifacts). The OS lock is untracked coordination, not stored report data.
A commit and successful push precede Telegram delivery. `sending` is pushed before
each send and `sent` plus message ID afterward. Failed pushes fail the run. Git
rejects divergent remote history rather than automatically merging audit data.
Inspect and synchronize the checkout manually before retrying. Failed local
commits can be pushed on recovery; they never authorize replay of buffered news.
Only an explicit `status` or `resolve-delivery` command reads historical records.

`collect` and `preview` also persist their results to the backing repository;
`--output` is an optional additional export. They do not deliver Telegram messages.
`validate` checks config without opening Git or making network requests. There is
no SQLite backend, compatibility fallback, migration or delivery-history filter.
Fresh installation requires an existing remote branch, which can contain a README.
The cutover removes the old application data only; preserve independently owned
Windmill scheduling state, gateway ledgers and active secrets.

The default client input allowance is 262144. The client uses
`AI_DASH_GATEWAY_INPUT_LIMIT` (default 262144) with framing headroom to split
oversized ranking and summary batches. Explicit gateway input-limit rejections
also split recursively without dropping candidates. Unknown outcomes and unrelated
errors are never retried through this path. Keep this setting aligned with the
project-owned gateway policy; spending caps and provider credentials remain there.

r/singularity uses the approved Reddit OAuth Data API because its public RSS can
reject this host. Provision `reddit_client_id`, `reddit_client_secret`, and
`reddit_user_agent` as one-value files in this project's private runtime secret
directory (directory mode 0700, files mode 0600). Use a descriptive ai-dash
User-Agent with the Reddit account owner's contact. The worker mounts only these
files read-only; values are never copied into source, images, artifacts or logs.
`AI_DASH_REDDIT_CLIENT_ID_FILE`, `AI_DASH_REDDIT_CLIENT_SECRET_FILE`, and
`AI_DASH_REDDIT_USER_AGENT_FILE` can override the default mounted paths for an
operator's standalone CLI. OAuth access tokens remain in memory. No other
project's runtime or Windmill credentials are accessed by the application.

## Public-source fetching

Feed, HTML, article, YouTube and Nitter connections reject private or mixed
public/private DNS results, pin the connection to a checked IP and retain the
original HTTP Host and TLS certificate identity. Redirect targets pass the same
checks. Public-source clients ignore environment proxies, request identity
encoding and reject compressed responses before decoding. Source responses are
streamed with a 12 MB limit; article evidence has a 2 MB limit. A publisher that
does not honor identity encoding is recorded unavailable rather than decoded
without a bound. Credential-bearing Reddit, gateway and Telegram clients remain
separate from this transport.

Run `scripts/smoke-test.sh` after deployment. It reads the gateway token inside
the worker; the operator does not need direct host access to the protected file.
The check verifies readiness and infrastructure, not paid inference quality or
Telegram notification delivery. Registration preserves existing schedule states;
new schedules default to disabled until explicitly enabled with bot preflight.

`ai-dash status` is a read-only inspection of the Git checkout's audit JSON. It does
not fetch/push, require SSH credentials, acquire the report-writer lock, or change
state. It remains available during an active report run. Missing or malformed
audit data fails the check instead of pretending the store is healthy. Health
monitors should evaluate the latest delivery per report (`reports`), alongside
Windmill's latest completed flow results, rather than treating all historical
`outbox`/`unresolved` totals as a delivery backlog. Reports never read this projection.
