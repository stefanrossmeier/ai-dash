from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, model_validator

from ai_dash.cadence import freshness_for_slots
from ai_dash.models import Model, Settings


class Report(Model):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    title: str
    report_kind: Literal["editorial", "openrouter_rankings"] = "editorial"
    enabled: bool = True
    categories: list[str] = []
    source_ids: list[str] = []
    exclude_ids: list[str] = []
    slots: list[str]
    focus: str
    max_stories: int = Field(default=12, ge=1, le=30)
    max_paper_stories: int = Field(default=6, ge=0, le=30)
    max_per_source: int = Field(default=25, ge=1, le=100)
    send_empty: bool = False
    require_dated_content: bool = False
    no_llm: bool = False
    x_only: bool = False
    min_score: int | None = Field(default=None, ge=0, le=100)
    min_impact: int | None = Field(default=None, ge=0, le=100)
    min_breadth: int | None = Field(default=None, ge=0, le=100)
    min_novelty: int | None = Field(default=None, ge=0, le=100)
    min_quality: int | None = Field(default=None, ge=0, le=100)
    min_tier: int | None = Field(default=None, ge=1, le=5)
    reject_routine_updates: bool | None = None
    ranking_prompt: str | None = None
    ranking_policy: Literal["ai-impact-v2", "research-discovery-v1"] = "ai-impact-v2"
    ranking_excerpt_chars: int | None = Field(default=None, ge=200, le=3000)


class Reports(Model):
    reports: list[Report]

    @model_validator(mode="after")
    def unique_reports(self):
        if len({r.id for r in self.reports}) != len(self.reports):
            raise ValueError("report IDs must be unique")
        for report in self.reports:
            Settings(sources=[], slots=report.slots)
            if report.x_only and not report.slots:
                raise ValueError("X report needs at least one daily slot")
        return self


def load_reports(path: Path) -> Reports:
    return Reports.model_validate(yaml.safe_load(path.read_text()))


def select_report(
    settings: Settings, reports: Reports, report_id: str, *, now: datetime | None = None
) -> Settings:
    report = next((r for r in reports.reports if r.id == report_id), None)
    if report is None:
        raise ValueError(f"unknown report: {report_id}")
    by_id = {s.id: s for s in settings.sources}
    if set(report.source_ids + report.exclude_ids) - by_id.keys():
        raise ValueError("report references an unknown source ID")
    selected = []
    for source in settings.sources:
        include = source.category in report.categories or source.id in report.source_ids
        if not include or source.id in report.exclude_ids or source.kind == "manual":
            continue
        if report.x_only:
            if source.kind != "x" or source.id not in report.source_ids:
                raise ValueError("X report requires explicit X source IDs")
            selected.append(source.model_copy(update={"enabled": True}))
        elif source.kind != "x" and source.enabled:
            selected.append(source)
    if not selected and report.report_kind != "openrouter_rankings":
        raise ValueError(f"report has no sources: {report_id}")
    if report.x_only and len(selected) > 14:
        raise ValueError("daily X watchlist is limited to fourteen accounts")
    data = settings.model_dump()
    data.update(
        sources=[s.model_dump() for s in selected],
        slots=report.slots,
        report_id=report.id,
        report_title=report.title,
        report_kind=report.report_kind,
        editorial_focus=report.focus,
        max_stories=report.max_stories,
        max_paper_stories=report.max_paper_stories,
        max_per_source=report.max_per_source,
        x_enabled=report.x_only,
        send_empty=report.send_empty,
        require_dated_content=report.require_dated_content,
        no_llm=report.no_llm,
        ranking_policy=report.ranking_policy,
        freshness_hours=freshness_for_slots(report.slots, settings.timezone, now),
    )
    if report.min_score is not None:
        data["min_score"] = report.min_score
    for gate in ("min_impact", "min_breadth", "min_novelty", "min_quality", "min_tier"):
        value = getattr(report, gate)
        if value is not None:
            data[gate] = value
    if report.reject_routine_updates is not None:
        data["reject_routine_updates"] = report.reject_routine_updates
    if report.ranking_excerpt_chars is not None:
        data["ranking_excerpt_chars"] = report.ranking_excerpt_chars
    if report.ranking_prompt is not None:
        data["ranking_prompt"] = report.ranking_prompt
    return Settings.model_validate(data)
