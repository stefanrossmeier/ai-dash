from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from ai_dash.audit import selection_policy
from ai_dash.content import hydrate
from ai_dash.delivery import Telegram, flush
from ai_dash.freshness import assess_freshness
from ai_dash.gateway import Gateway
from ai_dash.models import Artifact, Item, Settings, Story
from ai_dash.presentation import render
from ai_dash.processing import deduplicate, rank
from ai_dash.retrieval import collect
from ai_dash.storage import StorageConfig, Store, exclusive


def build(
    settings: Settings,
    gateway: Gateway,
    prompt: Path,
    *,
    no_x: bool = False,
    checkpoint: Path | None = None,
) -> Artifact:
    now = datetime.now(UTC)
    start = now - timedelta(hours=settings.freshness_hours)
    if settings.ranking_prompt:
        prompt = prompt.parent / settings.ranking_prompt
    raw, coverage = collect(settings, gateway, now, no_x=no_x)
    selection_log = []
    review_items = deduplicate(raw, start, now)
    policy = selection_policy(settings, prompt)
    if checkpoint is not None:
        temporary = checkpoint.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(
                {
                    "created_at": now.isoformat(),
                    "selection_policy": policy,
                    "items": [i.model_dump(mode="json") for i in raw],
                    "coverage": [c.model_dump(mode="json") for c in coverage],
                    "traces": [] if settings.no_llm else gateway.traces,
                }
            )
        )
        temporary.replace(checkpoint)
    # Preserve failure diagnostics above, even during a total outage.
    if not any(c.status in {"ok", "empty"} for c in coverage):
        raise RuntimeError("no source produced dated items; refusing an empty successful edition")
    if settings.no_llm:
        candidates = deduplicate(raw, start, now)
        if settings.require_dated_content:
            candidates = _dated_candidates(candidates, settings, start, now, selection_log)
        candidates = sorted(
            candidates,
            key=lambda item: item.published_at,
            reverse=True,
        )
        stories = [
            Story(item=item, score=0, summary="") for item in candidates[: settings.max_stories]
        ]
        traces = []
    else:
        candidates = review_items
        candidates, hydration_log = hydrate(candidates, settings)
        selection_log.extend(hydration_log)
        hydrated_items = candidates
        if settings.require_dated_content:
            candidates = _dated_candidates(candidates, settings, start, now, selection_log)
        freshness_passed_ids = {i.id for i in candidates}
        # Linked articles must pass the window again using their verified publisher dates.
        candidates = deduplicate(candidates, start, now)
        retained = {i.id for i in candidates}
        selection_log.extend(
            {
                "stage": "window",
                "id": i.id,
                "status": "outside_window"
                if not start <= i.published_at < now
                else "duplicate_after_hydration",
            }
            for i in hydrated_items
            if i.id not in retained and i.id in freshness_passed_ids
        )
        review_items = list({i.id: i for i in [*review_items, *hydrated_items]}.values())
        evidence = [i for i in candidates if len(i.text.strip()) >= 80]
        selection_log.extend(
            {"stage": "evidence", "id": i.id, "status": "insufficient_evidence"}
            for i in candidates
            if i not in evidence
        )
        try:
            stories = (
                rank(evidence, settings, gateway, prompt, audit=selection_log) if evidence else []
            )
        finally:
            if checkpoint is not None:
                data = json.loads(checkpoint.read_text())
                data.update(
                    selection_log=selection_log,
                    review_items=[i.model_dump(mode="json") for i in review_items],
                    candidates=[i.model_dump(mode="json") for i in candidates],
                    traces=gateway.traces,
                )
                temporary = checkpoint.with_suffix(".tmp")
                temporary.write_text(json.dumps(data))
                temporary.replace(checkpoint)
        traces = gateway.traces
    if settings.no_llm and checkpoint is not None:
        data = json.loads(checkpoint.read_text())
        data.update(
            selection_log=selection_log,
            candidates=[i.model_dump(mode="json") for i in candidates],
            traces=traces,
        )
        temporary = checkpoint.with_suffix(".tmp")
        temporary.write_text(json.dumps(data))
        temporary.replace(checkpoint)
    warnings = [
        f"source {c.source_id}: {c.status}"
        for c in coverage
        if c.status in {"unavailable", "undated", "search_required"}
    ]
    if not settings.no_llm and len(evidence) < len(candidates):
        warnings.append(f"{len(candidates) - len(evidence)} candidates lack usable evidence")
    stats = {
        "items_dated": len(raw),
        "items_24h": sum(now - timedelta(hours=24) <= i.published_at < now for i in raw),
        "items_in_window": sum(start <= i.published_at < now for i in raw),
        "candidates_deduplicated": len(candidates),
        "candidates_evidenced": 0 if settings.no_llm else len(evidence),
        "candidates_ranked": sum(r["stage"] == "ranking" and "id" in r for r in selection_log),
        "candidates_policy_rejected": sum(r.get("status") == "rejected" for r in selection_log),
        "candidates_freshness_rejected": sum(
            r.get("stage") == "freshness" and r.get("status") != "dated_content"
            for r in selection_log
        ),
        "hydration_requests": 0 if settings.no_llm else len(hydration_log),
        "health_warnings": len(warnings),
        "selected": len(stories),
    }
    for status in (
        "ok",
        "empty",
        "unavailable",
        "undated",
        "manual",
        "search_required",
        "disabled",
    ):
        stats["sources_" + status] = sum(c.status == status for c in coverage)
    return Artifact(
        report_id=settings.report_id,
        report_title=settings.report_title,
        send_empty=settings.send_empty,
        example=settings.example,
        no_llm=settings.no_llm,
        run_id=now.strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:10],
        created_at=now,
        window_start=start,
        window_end=now,
        stories=stories,
        candidates=candidates,
        coverage=coverage,
        traces=traces,
        stats=stats,
        review_items=review_items,
        selection_policy=policy,
        selection_log=selection_log,
        health_warnings=warnings,
    )


def _dated_candidates(
    items: list[Item],
    settings: Settings,
    start: datetime,
    end: datetime,
    selection_log: list[dict],
) -> list[Item]:
    eligible = []
    for item in items:
        assessment = assess_freshness(item, settings, start, end)
        if not assessment.eligible:
            selection_log.append(
                {
                    "stage": "freshness",
                    "id": item.id,
                    "status": assessment.status,
                    "date_basis": item.date_basis,
                }
            )
            continue
        if assessment.content_date is not None and assessment.content_date != item.published_at:
            item = item.model_copy(
                update={
                    "published_at": assessment.content_date,
                    "date_basis": "publication",
                }
            )
        eligible.append(item)
    return eligible


def run(
    settings: Settings,
    gateway: Gateway,
    prompt: Path,
    data_dir: Path,
    telegram: Telegram,
    destination: str,
    *,
    no_x: bool = False,
    storage_config: StorageConfig | None = None,
) -> dict:
    with exclusive(data_dir):
        store = Store(data_dir, storage_config)
        try:
            telegram.check(destination)
            (data_dir / "collections").mkdir(exist_ok=True)
            artifact = build(
                settings,
                gateway,
                prompt,
                no_x=no_x,
                checkpoint=data_dir / "collections" / f"{settings.report_id}-latest.json",
            )
            messages = render(artifact, settings.timezone)
            path = store.persist(artifact, messages, destination)
            try:
                sent = flush(store, telegram, destination)
            except Exception:
                store.discard_unsent()
                raise
            for warning in artifact.health_warnings:
                logging.warning("AI Dash %s: %s", settings.report_id, warning)
            return {
                "run_id": artifact.run_id,
                "artifact_path": str(path),
                "review_path": str(
                    data_dir / "reviews" / settings.report_id / f"{artifact.run_id}.md"
                ),
                "messages_sent": sent,
                "messages_resumed": 0,
                "messages_discarded": 0,
                "stats": artifact.stats,
                "health_warnings": artifact.health_warnings,
            }
        finally:
            # Preserve collection/ranking diagnostics even when generation fails.
            store.sync("data: persist collection diagnostics")
            store.close()
