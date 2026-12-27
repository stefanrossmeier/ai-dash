"""Policy metadata and operator-only reviews; no historical input to generation."""

from __future__ import annotations

import hashlib
import html
import json
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from ai_dash.models import Artifact, Settings


def selection_policy(settings: Settings, prompt: Path) -> dict:
    if settings.no_llm:
        return {
            "id": "no-llm",
            "order": "newest_first",
            "max_stories": settings.max_stories,
            "require_dated_content": settings.require_dated_content,
        }
    research = settings.ranking_policy == "research-discovery-v1"
    return {
        "id": settings.ranking_policy,
        "alias": settings.ranking_alias,
        "prompt": prompt.name,
        "prompt_sha256": hashlib.sha256(prompt.read_bytes()).hexdigest()
        if prompt.exists()
        else None,
        "prompt_text": prompt.read_text() if prompt.exists() else None,
        "editorial_focus": settings.editorial_focus,
        "require_dated_content": settings.require_dated_content,
        "excerpt_chars": settings.ranking_excerpt_chars,
        "thresholds": {
            k: getattr(settings, k)
            for k in (
                "min_score",
                "min_impact",
                "min_breadth",
                "min_novelty",
                "min_quality",
                "min_tier",
                "reject_routine_updates",
                "max_stories",
                "max_paper_stories",
            )
        },
        "score_weights": {"rank_score": 0.50, "impact": 0.20, "novelty": 0.10, "quality": 0.20}
        if research
        else {
            "harmonic_mean_impact_breadth": 0.65,
            "rank_score": 0.15,
            "novelty": 0.10,
            "quality": 0.10,
        },
    }


def selection_review(artifact: Artifact, *, kind: str = "report") -> dict:
    selected = {s.item.id: n for n, s in enumerate(artifact.stories, 1)}
    items = {i.id: i for i in [*artifact.review_items, *artifact.candidates]}
    items.update({s.item.id: s.item for s in artifact.stories})
    events = {}
    for event in artifact.selection_log:
        if "id" in event:
            events.setdefault(event["id"], []).append(event)
    rows = []
    for item in items.values():
        trail = events.get(item.id, [])
        rank = next((e for e in trail if e["stage"] == "ranking"), {})
        final = next((e for e in reversed(trail) if e["stage"] == "freshness"), None)
        if final is None:
            final = next(
                (
                    e
                    for e in reversed(trail)
                    if e["stage"] in {"selection", "consolidation", "evidence", "window"}
                ),
                {},
            )
        if item.id in selected:
            if artifact.report_kind == "openrouter_rankings":
                selection = next((event for event in trail if event["stage"] == "selection"), {})
                reason = (
                    f"OpenRouter {selection['period']} ranking position {selection['position']}."
                    if selection
                    else "Selected in the OpenRouter rankings."
                )
            else:
                reason = "Selected within the configured story and paper caps."
            outcome, reasons = "selected", [reason]
        elif rank.get("status") == "rejected":
            outcome, reasons = "rejected", rank.get("rejection_reasons", [])
        elif final:
            outcome, reasons = final["status"], [final["status"]]
        elif artifact.no_llm:
            outcome, reasons = (
                "story_cap",
                ["Newest eligible items filled the configured story cap."],
            )
        elif trail and trail[-1]["stage"] == "hydration":
            outcome, reasons = "missing_evidence", [trail[-1]["status"]]
        else:
            outcome, reasons = "not_ranked", ["No eligible evidence reached ranking."]
        rows.append(
            {
                "id": item.id,
                "title": item.title,
                "url": item.url,
                "source": item.source,
                "source_id": item.source_id,
                "published_at": item.published_at.isoformat(),
                "date_basis": item.date_basis,
                "outcome": outcome,
                "selected_position": selected.get(item.id),
                "score": rank.get("score"),
                "model_reason": rank.get("reason"),
                "reasons": reasons,
                "scores": {
                    k: rank[k]
                    for k in ("rank_score", "impact", "breadth", "novelty", "quality", "tier")
                    if k in rank
                },
                "model_input": rank.get("model_input"),
                "events": trail,
                "representative": final.get("representative"),
            }
        )
    rows.sort(
        key=lambda row: (
            row["selected_position"] is None,
            row["selected_position"] or 0,
            -(row["score"] or 0),
            row["id"],
        )
    )
    return {
        "schema_version": 1,
        "kind": kind,
        "run_id": artifact.run_id,
        "report_id": artifact.report_id,
        "report_title": artifact.report_title,
        "report_kind": artifact.report_kind,
        "created_at": artifact.created_at.isoformat(),
        "window_start": artifact.window_start.isoformat(),
        "window_end": artifact.window_end.isoformat(),
        "policy": artifact.selection_policy or {"id": "not_recorded_in_legacy_artifact"},
        "report_data": artifact.report_data,
        "counts": dict(Counter(row["outcome"] for row in rows)),
        "coverage": [c.model_dump(mode="json") for c in artifact.coverage],
        "health_warnings": artifact.health_warnings,
        "items": rows,
    }


def _cell(value: object) -> str:
    text = html.escape(str(value if value is not None else "—"))
    for char in ("\\", "`", "*", "_", "[", "]", "|"):
        text = text.replace(char, "\\" + char)
    return " ".join(text.split())


def render_review(review: dict) -> str:
    lines = [
        f"# Selection review: {_cell(review['report_title'])}",
        "",
        f"Run: `{review['run_id']}` · {review['kind']} · {review['created_at']}",
        "",
        f"Window: {review['window_start']} → {review['window_end']}",
        "",
        f"[Full JSON audit](./{review['run_id']}.json)",
        "",
        "This is an audit of editorial selection, not a Telegram delivery receipt.",
        "",
        "## Counts",
        "",
        "```json",
        json.dumps(review["counts"], indent=2),
        "```",
        "",
    ]
    if review.get("report_data") is not None:
        lines.extend(
            [
                "## Data report snapshots",
                "",
                "```json",
                json.dumps(review["report_data"], indent=2, ensure_ascii=False),
                "```",
                "",
            ]
        )
    for selected, heading in ((True, "Selected"), (False, "Not selected")):
        lines.extend(
            [
                "## " + heading,
                "",
                "| Story | Decision | Score | Why |",
                "| --- | --- | ---: | --- |",
            ]
        )
        rows = [r for r in review["items"] if (r["outcome"] == "selected") == selected]
        for row in rows:
            url = quote(row["url"], safe="/:?&=%#@+,_-.~")
            why = "; ".join(row["reasons"])
            if row["model_reason"]:
                why += ". Model: " + row["model_reason"]
            lines.append(
                f"| [{_cell(row['title'])}]({url}) | {_cell(row['outcome'])} | "
                f"{_cell(row['score'])} | {_cell(why)} |"
            )
        if not rows:
            lines.append("| — | None | — | — |")
        lines.append("")
    lines.extend(
        [
            "## Policy and thresholds",
            "",
            "```json",
            json.dumps(review["policy"], indent=2, ensure_ascii=False),
            "```",
            "",
            "The matching JSON review contains every score dimension, exact model input, "
            "and the item’s hydration/ranking/deduplication/cap events.",
            "",
            "## Source coverage",
            "",
            "| Source | State | Dated | Fresh |",
            "| --- | --- | ---: | ---: |",
        ]
    )
    lines.extend(
        f"| {_cell(c['source_id'])} | {_cell(c['status'])} | {c['items']} | {c['fresh']} |"
        for c in review["coverage"]
    )
    return "\n".join(lines) + "\n"


def inspect_review(root: Path, report_id: str | None, run_id: str | None = None) -> dict:
    """Project an existing immutable artifact; no Git/network calls or state writes."""
    artifacts = []
    for path in (root / "artifacts").rglob("*.json"):
        if run_id and path.stem != run_id:
            continue
        artifact = Artifact.model_validate_json(path.read_text())
        if report_id is None or artifact.report_id == report_id:
            artifacts.append(artifact)
    if not artifacts:
        raise ValueError("no matching report artifact found")
    return selection_review(max(artifacts, key=lambda a: a.created_at))
