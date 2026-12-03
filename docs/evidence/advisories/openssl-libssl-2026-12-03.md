# openssl-libssl restricted-profile advisory assessment — 2026-12-03

Review date: 2026-12-03. Assessment expiry: 2027-01-02T00:00:00+00:00.

## Why this family is present and worker reachability

These native network/TLS components are inherited from the upstream Windmill Community Edition base image, which this repository does not own. AI Dash uses the Python runtime and its TLS/network stack to collect report sources and call its configured services. This functionality is exercised, and outbound network access is only through the egress proxy. For findings with Grype state `wont-fix` or `not-fixed`, no upstream fix is recorded and the owner explicitly accepts the residual risk until expiry; the component is not described as unreachable.

The worker runs AI Dash's `f/ai_dash` report pipeline: `ai_news`, `blogs`, `company`, `research_oss`, `singularity`, `youtube`, and `x_major`. It does not execute PHP, Deno, .NET, or Go code; it has no interactive shell; it performs no untrusted archive extraction; and outbound egress is only through the proxy.

A Grype `fixed` finding uses the approved `not_affected_restricted_profile` disposition for this worker profile. That disposition does not mean an available fix was applied or that arbitrary use is safe.

For any component the report pipeline executes and whose Grype fix state is `wont-fix` or `not-fixed`, the upstream fix is unavailable and the owner explicitly accepts the residual risk through the assessment expiry. The disposition does not claim that such an executed component is unreachable.

## Advisory evidence

| CVE | Severity | Grype fix state | Affected component tuples |
| --- | --- | --- | --- |
| CVE-2026-107493 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-107494 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-107496 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-121482 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-124709 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-84786 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-88823 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-95691 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |
| CVE-2026-95692 | High | wont-fix | libssl3t64@3.5.9-1~deb13u1 (deb); openssl-provider-legacy@3.5.9-1~deb13u1 (deb); openssl@3.5.9-1~deb13u1 (deb) |

## Approval provenance

Repository owner approval: 2026-12-03. Recorded by GitHub Copilot CLI. This disposition applies only to the assessed AI Dash worker image identity and restricted `f/ai_dash` report-pipeline profile; it is not a general clean-scan claim.
