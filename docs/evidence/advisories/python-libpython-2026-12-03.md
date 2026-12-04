# python-libpython restricted-profile advisory assessment — 2026-12-03

Review date: 2026-12-03. Assessment expiry: 2027-01-02T00:00:00+00:00.

## Why this family is present and worker reachability

AI Dash is built for Python 3.12, and the scan records a Python 3.12.16 Windmill toolchain for that runtime. The Python findings in this family are instead for Debian's Python 3.13 packages and the Python 3.14 bundled with AWS CLI in the upstream Windmill Community Edition image; AI Dash's report process does not invoke those alternate runtimes. For findings with Grype state `wont-fix` or `not-fixed`, no upstream fix is recorded and the owner explicitly accepts the residual risk until expiry. This does not claim the Python 3.12 runtime used by AI Dash is unreachable.

The worker runs AI Dash's `f/ai_dash` report pipeline: `ai_news`, `blogs`, `company`, `research_oss`, `singularity`, `youtube`, and `x_major`. It does not execute PHP, Deno, .NET, or Go code; it has no interactive shell; it performs no untrusted archive extraction; and outbound egress is only through the proxy.

A Grype `fixed` finding uses the approved `not_affected_restricted_profile` disposition for this worker profile. That disposition does not mean an available fix was applied or that arbitrary use is safe.

For any component the report pipeline executes and whose Grype fix state is `wont-fix` or `not-fixed`, the upstream fix is unavailable and the owner explicitly accepts the residual risk through the assessment expiry. The disposition does not claim that such an executed component is unreachable.

## Advisory evidence

| CVE | Severity | Grype fix state | Affected component tuples |
| --- | --- | --- | --- |
| CVE-2026-115557 | Critical | fixed | python@3.14.8 (binary) |
| CVE-2026-15308 | High | wont-fix | libpython3.13-minimal@3.13.5-2+deb13u5 (deb); libpython3.13-stdlib@3.13.5-2+deb13u5 (deb); python3.13-minimal@3.13.5-2+deb13u5 (deb); python3.13@3.13.5-2+deb13u5 (deb) |
| CVE-2026-19445 | Critical | wont-fix | libpython3.13-minimal@3.13.5-2+deb13u5 (deb); libpython3.13-stdlib@3.13.5-2+deb13u5 (deb); python3.13-minimal@3.13.5-2+deb13u5 (deb); python3.13@3.13.5-2+deb13u5 (deb) |
| CVE-2026-19553 | High | wont-fix | libpython3.13-minimal@3.13.5-2+deb13u5 (deb); libpython3.13-stdlib@3.13.5-2+deb13u5 (deb); python3.13-minimal@3.13.5-2+deb13u5 (deb); python3.13@3.13.5-2+deb13u5 (deb) |
| CVE-2026-7210 | High | wont-fix | libpython3.13-minimal@3.13.5-2+deb13u5 (deb); libpython3.13-stdlib@3.13.5-2+deb13u5 (deb); python3.13-minimal@3.13.5-2+deb13u5 (deb); python3.13@3.13.5-2+deb13u5 (deb) |
| CVE-2026-82049 | High | wont-fix | libpython3.13-minimal@3.13.5-2+deb13u5 (deb); libpython3.13-stdlib@3.13.5-2+deb13u5 (deb); python3.13-minimal@3.13.5-2+deb13u5 (deb); python3.13@3.13.5-2+deb13u5 (deb) |

## Approval provenance

Repository owner approval: 2026-12-03. Recorded by GitHub Copilot CLI. This disposition applies only to the assessed AI Dash worker image identity and restricted `f/ai_dash` report-pipeline profile; it is not a general clean-scan claim.
