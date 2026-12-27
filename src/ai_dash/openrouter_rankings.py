from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import Field

from ai_dash.models import Model
from ai_dash.network import bounded_get, public_client

DAY_URL = "https://openrouter.ai/api/frontend/v1/public/stats/rankings/models?view=day"
WEEK_URL = "https://openrouter.ai/api/frontend/v1/public/stats/rankings/models?view=week"
CATALOG_URL = "https://openrouter.ai/api/v1/models"


class RankingEntry(Model):
    model_permaslug: str
    name: str
    tokens: int | float = Field(ge=0, allow_inf_nan=False)
    change: float | None = Field(default=None, allow_inf_nan=False)


class OpenRouterRankings(Model):
    day_snapshot: str
    week_snapshot: str
    day: list[RankingEntry]
    week: list[RankingEntry]


def parse_snapshot(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def _json(client: httpx.Client, url: str) -> Any:
    response = bounded_get(client, url, limit=12_000_000)
    return json.loads(response.content)


def _catalog_names(payload: Any) -> dict[str, str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("OpenRouter model catalog has an invalid response")
    names = {}
    for row in payload["data"]:
        if (
            isinstance(row, dict)
            and isinstance(row.get("id"), str)
            and isinstance(row.get("name"), str)
            and row["id"]
            and row["name"]
        ):
            names[row["id"]] = row["name"]
    return names


def _date_suffix(slug: str) -> re.Match[str] | None:
    return re.fullmatch(r"(.+)-(20\d{2})(\d{2})(\d{2})", slug)


def _model_name(slug: str, names: dict[str, str]) -> str:
    if slug in names:
        return names[slug]
    date = _date_suffix(slug)
    if date:
        base, _, month, day = date.groups()
        return names.get(f"{base}-{month}{day}", names.get(base, slug))
    return slug


def _disambiguate(entries: list[RankingEntry]) -> None:
    owners: dict[str, set[str]] = {}
    for entry in entries:
        owners.setdefault(entry.name, set()).add(entry.model_permaslug)

    # Disambiguate collisions per section, including collisions with existing names.
    assigned: dict[str, str] = {}
    for entry in entries:
        slug = entry.model_permaslug
        if slug in assigned:
            entry.name = assigned[slug]
            continue
        if len(owners[entry.name]) == 1:
            continue
        date = _date_suffix(slug)
        suffix = f"{date[2]}-{date[3]}-{date[4]}" if date else slug
        candidate = f"{entry.name} ({suffix})"
        if candidate in owners and owners[candidate] != {slug}:
            candidate = f"{entry.name} ({slug})"
        base = candidate
        number = 2
        while candidate in owners and owners[candidate] != {slug}:
            candidate = f"{base} #{number}"
            number += 1
        owners.setdefault(candidate, set()).add(slug)
        assigned[slug] = candidate
        entry.name = candidate


def _top_ten(payload: Any, names: dict[str, str]) -> tuple[str, list[RankingEntry]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("OpenRouter rankings have an invalid response")
    rows = payload["data"]
    if not rows:
        raise ValueError("OpenRouter rankings contain no snapshot")

    parsed = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("date"), str):
            raise ValueError("OpenRouter rankings contain an invalid row")
        try:
            snapshot = parse_snapshot(row["date"])
        except ValueError:
            raise ValueError("OpenRouter rankings contain an invalid snapshot date") from None
        parsed.append((snapshot, row))

    newest = max(snapshot for snapshot, _ in parsed)
    latest_date = next(row["date"] for snapshot, row in parsed if snapshot == newest)
    ranked = []
    for snapshot, row in parsed:
        if snapshot != newest or row.get("variant") != "standard":
            continue
        slug = row.get("model_permaslug")
        tokens = row.get("rankingMetricValue")
        change = row.get("change")
        if (
            not isinstance(slug, str)
            or not slug
            or isinstance(tokens, bool)
            or not isinstance(tokens, (int, float))
            or (isinstance(tokens, float) and not math.isfinite(tokens))
            or tokens < 0
            or (
                change is not None
                and (
                    isinstance(change, bool)
                    or not isinstance(change, (int, float))
                    or (isinstance(change, float) and not math.isfinite(change))
                )
            )
        ):
            raise ValueError("OpenRouter rankings contain invalid model statistics")
        ranked.append(
            (
                tokens,
                RankingEntry(
                    model_permaslug=slug,
                    name=_model_name(slug, names),
                    tokens=tokens,
                    change=change,
                ),
            )
        )
    ranked.sort(key=lambda row: row[0], reverse=True)
    entries = [entry for _, entry in ranked[:10]]
    _disambiguate(entries)
    return latest_date, entries


def fetch_rankings() -> tuple[OpenRouterRankings, list[str]]:
    with public_client(timeout=20) as client:
        try:
            day_payload = _json(client, DAY_URL)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise RuntimeError(
                f"OpenRouter day rankings request failed ({type(exc).__name__})"
            ) from None
        try:
            week_payload = _json(client, WEEK_URL)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise RuntimeError(
                f"OpenRouter week rankings request failed ({type(exc).__name__})"
            ) from None
        warnings = []
        try:
            names = _catalog_names(_json(client, CATALOG_URL))
        except (httpx.HTTPError, OSError, ValueError) as exc:
            names = {}
            warnings.append(
                f"OpenRouter model catalog unavailable; using model slugs ({type(exc).__name__})."
            )

    day_snapshot, day = _top_ten(day_payload, names)
    week_snapshot, week = _top_ten(week_payload, names)
    if not day or not week:
        raise ValueError("OpenRouter's latest standard snapshot has no ranked models")
    return (
        OpenRouterRankings(
            day_snapshot=day_snapshot,
            week_snapshot=week_snapshot,
            day=day,
            week=week,
        ),
        warnings,
    )


def format_tokens(value: int | float) -> str:
    for unit, threshold in (("T", 1_000_000_000_000), ("B", 1_000_000_000), ("M", 1_000_000)):
        if value >= threshold:
            return f"{value / threshold:.1f}{unit}"
    return f"{value:,.0f}"


def format_change(value: float | None) -> str:
    return "new" if value is None else f"{value * 100:+.1f}%"
