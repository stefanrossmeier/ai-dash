```text
     █████╗ ██╗    ██████╗  █████╗ ███████╗██╗  ██╗
    ██╔══██╗██║    ██╔══██╗██╔══██╗██╔════╝██║  ██║
    ███████║██║    ██║  ██║███████║███████╗███████║
    ██╔══██║██║    ██║  ██║██╔══██║╚════██║██╔══██║
    ██║  ██║██║    ██████╔╝██║  ██║███████║██║  ██║
    ╚═╝  ╚═╝╚═╝    ╚═════╝ ╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝

              Self-hosted AI news briefings

      source evidence · editorial selection · Telegram delivery
```

# AI Dash

Self-hosted AI news briefings delivered to Telegram. AI Dash collects public feeds,
articles, model hubs, releases, community posts and video uploads; ranks relevant
developments; and keeps inspectable evidence of selection and delivery.

This is a single-operator reference application, not a hardened multi-tenant service. Start with the
[key-free quickstart](QUICKSTART.md). Source licensing and deployment-component
licensing are separate; see [third-party notices](THIRD_PARTY_NOTICES.md).

## Reports

| Report | Inputs | Europe/Berlin slots |
| --- | --- | --- |
| Company & Product Updates | Company blogs and product announcements | 07:30, 17:30 |
| Blogs & Analysis | Independent commentary and newsletters | 12:30 |
| Research & Open Source | Papers, model hubs, releases and engineering discoveries | 15:30 |
| X — AI Voices | Fourteen configured public accounts through Nitter RSS | 07:45, 11:45, 19:45 |
| Reddit — r/singularity Daily | Approved Reddit OAuth listing | 08:30, 18:30 |
| AI News — Tech Press Digest | Four configured tech-press feeds | 09:15, 19:15 |
| YouTube — New Videos | Upload feeds for configured channels; no LLM processing | 19:30 |
| OpenRouter Model Rankings | Public daily and weekly token-usage leaderboards; no LLM processing | 19:45 |

The 119-row source registry includes archived and manual entries; it is not a claim
that every source is collected or available. The configuration is authoritative:
[reports](config/reports.yaml), [sources](config/sources.yaml) and
[YouTube channels](config/youtube_channels.yaml).

## What makes it useful

Article hydration supplies evidence beyond headlines. Timestamp labels distinguish
publication, community submission, curation and repository activity. Deterministic
impact gates, event consolidation and paper caps control noise within each edition. Coverage and rejection diagnostics remain visible in private artifacts.

Retrieval windows follow the preceding scheduled interval plus a small overlap,
including uneven slots and daylight-saving changes. Failed unsent editions are
retained for audit; the next run retrieves fresh data. Report selection and timing
never read earlier artifacts, delivery records or Git history. All collection, preview,
report and delivery data is committed and pushed to the configured private backing
repository. See [storage configuration](config/storage.yaml).

AI Dash is a domain application alongside
[DailyDash](https://github.com/stefanrossmeier/daily-dash), which covers markets.
It uses an independently deployed
[LLM Gateway](https://github.com/stefanrossmeier/llm-gateway), with its own policy,
tokens and accounting. It does not require another application's runtime.

## Local checks

Requires Python 3.12+ on macOS or Linux, and `uv`. From this checkout:

```sh
uv sync --frozen --no-editable
uv run --no-sync ai-dash validate
./scripts/check.sh
```

These checks need no provider keys, Telegram account or running Windmill instance.
CI also scans the checkout and Git history for secrets with a pinned Gitleaks binary.

## Running a briefing

Deployment needs Docker Compose, an owned Windmill/database stack, a separate
authenticated gateway for model-backed reports, a Telegram bot/channel and approved
Reddit OAuth credentials for the configured Reddit report, plus a private Git backing
repository with a repository-scoped write deploy key. Start with
[deployment](docs/DEPLOYMENT.md), [Telegram](docs/TELEGRAM.md) and
[operations](docs/archdoc/OPERATIONS.md).

For manual inference, set `AI_DASH_GATEWAY_TOKEN_FILE` and an explicit
`AI_DASH_RUN_ID`; reuse that ID when recovering an interrupted request. `preview`
does not deliver messages, but model-backed previews can incur inference cost.
`collect` uses source networking without model inference; `run` can incur model
cost and posts to the configured Telegram channel.

Normal X collection uses free, volunteer-operated Nitter RSS, whose availability
and timeline completeness are not guaranteed. Ranking, consolidation and summaries
still use paid inference. The YouTube report lists uploads without watching videos,
retrieving transcripts or claiming to summarize their contents. OpenRouter rankings
use the public day/week JSON snapshots and model catalog; a missing catalog name
falls back to the API model slug.

## Documentation

- [Documentation index](docs/README.md) and [system evolution](docs/EVOLUTION.md)
- [Repository map](docs/archdoc/REPO_MAP.md), [architecture](docs/archdoc/ARCHITECTURE.md),
  [interfaces](docs/archdoc/API_SURFACE.md), [operations](docs/archdoc/OPERATIONS.md)
- [Source provenance](docs/SOURCES.md) and [impact policy](docs/IMPACT_RANKING.md)
- [Security policy](SECURITY.md) and [publication readiness](docs/PUBLICATION.md)

A completed job can select zero stories. Status distinguishes selection from
acknowledged message parts; neither a green job nor an acknowledged send proves
source completeness, factual accuracy or a Telegram client notification.

Private ledgers, channel identifiers, delivery history, raw operational evidence
and credentials belong outside published source. Never delete accounting state to
regain allowance. Licensed under [Apache 2.0](LICENSE).

## Inspect editorial decisions

Every new report writes a browsable `reviews/<report>/latest.md` and an immutable
`reviews/<report>/<run-id>.md` to the private backing repository. They list selected
and unselected candidates, scores, model reasons, failed gates, duplicates, evidence
failures and story/paper caps. The matching JSON includes exact model inputs,
individual dimensions, prompt text/hash and the effective thresholds. Preview
reviews are separate under `reviews/<report>/previews/`.

```sh
ai-dash review --report research_oss --format markdown
ai-dash review --report research_oss --run-id RUN_ID --format json
```

Inspection is read-only. These reviews never influence future selection or timing.
Research & Open Source uses its own discovery policy: practical usefulness and
supported specialist findings can qualify without a broad-impact/new-release claim.
