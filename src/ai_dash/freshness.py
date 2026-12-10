"""Central policy for admitting dated content to current-content reports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from ai_dash.models import Item, Settings

_DATED_GITHUB_ENTRY = re.compile(
    r"^/[^/]+/[^/]+/(?:releases/tag/[^/]+|commit/[0-9a-f]{7,40}|commits/[0-9a-f]{7,40})/?$",
    re.IGNORECASE,
)
_DATED_HF_ENTRY = re.compile(r"^/[^/]+/[^/]+/commit/[0-9a-f]{7,40}/?$", re.IGNORECASE)
_DATED_CHANGELOG_ENTRY = re.compile(
    r"/(?:changelog|changes|release-notes?)/20\d{2}[-/]\d{2}[-/]\d{2}(?:/|$)", re.I
)
_INDEX_PATHS = {
    "api",
    "blog",
    "blogs",
    "changelog",
    "docs",
    "documentation",
    "news",
    "press",
    "reference",
    "releases",
}


@dataclass(frozen=True)
class FreshnessAssessment:
    eligible: bool
    status: str
    content_date: datetime | None = None


def _is_evergreen_landing(url: str) -> bool:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    parts = [part for part in path.split("/") if part]
    if not parts:
        return True
    if host == "github.com" and len(parts) == 2:
        return True
    if (
        host == "huggingface.co"
        and len(parts) == 2
        and parts[0].lower() not in {"blog", "blogs", "papers"}
    ):
        return True
    if host == "github.com" and len(parts) >= 3:
        if parts[2].lower() in {
            "tree",
            "blob",
            "issues",
            "pulls",
            "projects",
            "actions",
            "security",
            "discussions",
            "wiki",
        }:
            return True
        if parts[2].lower() == "releases" and len(parts) == 3:
            return True
        if parts[2].lower() == "commits" and len(parts) == 3:
            return True
    if (
        host == "huggingface.co"
        and len(parts) >= 3
        and parts[2].lower()
        in {
            "tree",
            "blob",
        }
    ):
        return True
    if len(parts) == 1 and parts[0].lower() in _INDEX_PATHS:
        return True
    if parts and parts[-1].lower() in {"docs", "documentation", "reference"}:
        return True
    return bool(
        parts
        and parts[-1].lower() in {"index", "index.html", "latest", "main", "stable"}
        and any(
            part.lower() in {"api", "docs", "documentation", "reference"} for part in parts[:-1]
        )
    )


def _is_dated_repository_entry(url: str, source_kind: str | None) -> bool:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if source_kind == "github" and host == "github.com":
        return bool(_DATED_GITHUB_ENTRY.fullmatch(parsed.path))
    if source_kind == "hf_models" and host == "huggingface.co":
        return bool(_DATED_HF_ENTRY.fullmatch(parsed.path))
    return source_kind in {"feed", "html"} and bool(_DATED_CHANGELOG_ENTRY.search(parsed.path))


def assess_freshness(
    item: Item, settings: Settings, start: datetime, end: datetime
) -> FreshnessAssessment:
    """Assess publisher-content recency, never treating aggregator submission as proof."""
    if not settings.require_dated_content:
        return FreshnessAssessment(True, "policy_disabled", item.published_at)

    if _is_evergreen_landing(item.url):
        return FreshnessAssessment(False, "evergreen_landing_page")

    sources = {source.id: source for source in settings.sources}
    source_kind = sources[item.source_id].kind if item.source_id in sources else None
    if item.date_basis == "publication":
        content_date = item.published_at
    elif item.date_basis == "curation":
        content_date = item.original_published_at
    elif item.date_basis == "repository_update":
        if not _is_dated_repository_entry(item.url, source_kind):
            return FreshnessAssessment(False, "undated_repository_landing")
        content_date = item.original_published_at or item.published_at
    elif item.date_basis == "submission":
        if source_kind in {"reddit", "x"} and not item.discovered_via:
            content_date = item.published_at
        else:
            content_date = item.original_published_at
        if content_date is None:
            return FreshnessAssessment(False, "no_publisher_publication_date")
    else:
        return FreshnessAssessment(False, "no_publisher_publication_date")

    if content_date is None:
        return FreshnessAssessment(False, "no_publisher_publication_date")
    if not start <= content_date < end:
        return FreshnessAssessment(False, "outside_window", content_date)
    return FreshnessAssessment(True, "dated_content", content_date)
