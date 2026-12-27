import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from ai_dash.audit import render_review, selection_review
from ai_dash.models import Settings
from ai_dash.openrouter_rankings import (
    CATALOG_URL,
    DAY_URL,
    WEEK_URL,
    OpenRouterRankings,
    _catalog_names,
    _top_ten,
    fetch_rankings,
    format_change,
    format_tokens,
)
from ai_dash.pipeline import build
from ai_dash.presentation import render
from ai_dash.reports import load_reports, select_report

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def mock_client(monkeypatch, *, fail_catalog=False, fail_day=False):
    payloads = {
        DAY_URL: fixture("openrouter_rankings_day.json"),
        WEEK_URL: fixture("openrouter_rankings_week.json"),
        CATALOG_URL: fixture("openrouter_model_catalog.json"),
    }

    def handler(request):
        url = str(request.url)
        if fail_day and url == DAY_URL:
            raise httpx.ConnectError("day rankings unavailable")
        if fail_catalog and url == CATALOG_URL:
            raise httpx.ConnectError("catalog unavailable")
        return httpx.Response(200, json=payloads[url])

    monkeypatch.setattr(
        "ai_dash.openrouter_rankings.public_client",
        lambda **kwargs: httpx.Client(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_real_snapshot_fixtures_are_ranked_and_named(monkeypatch):
    mock_client(monkeypatch)

    rankings, warnings = fetch_rankings()

    assert not warnings
    assert rankings.day_snapshot == "2026-12-27 19:00:00"
    assert rankings.week_snapshot == "2026-12-26 00:00:00"
    assert len(rankings.day) == len(rankings.week) == 10
    for section in (rankings.day, rankings.week):
        names = {row.model_permaslug: row.name for row in section}
        assert names["deepseek/deepseek-v4.1-flash-20261214"] == (
            "DeepSeek: DeepSeek V4.1 Flash 1214"
        )
        assert names["deepseek/deepseek-v4.1-flash-20261017"] == (
            "DeepSeek: DeepSeek V4.1 Flash 1017"
        )
        assert names["tencent/hy4.1-flash-20261224"] == "Tencent: Hy4.1 flash"
        assert len(set(names.values())) == len(names)
    assert rankings.week[0].tokens == 110227319366779
    assert rankings.week[0].change == 0.12157961074322035


def test_name_resolution_precedence_and_collision_disambiguation():
    slugs = [
        "a/model-20261214",
        "a/model-20261017",
        "b/model-20261214",
        "c/other",
        "d/missing-20260101",
        "e/exact-20261214",
    ]
    names = {
        "a/model": "Shared",
        "b/model": "Shared",
        "c/other": "Shared (2026-12-14)",
        "e/exact-20261214": "Exact",
        "e/exact-1214": "Short",
        "e/exact": "Base",
    }
    payload = {
        "data": [
            {
                "date": "2026-12-27 00:00:00",
                "variant": "standard",
                "model_permaslug": slug,
                "rankingMetricValue": 10 - index,
            }
            for index, slug in enumerate(slugs)
        ]
    }

    _, entries = _top_ten(payload, names)
    resolved = {entry.model_permaslug: entry.name for entry in entries}

    assert resolved["a/model-20261214"] == "Shared (a/model-20261214)"
    assert resolved["a/model-20261017"] == "Shared (2026-10-17)"
    assert resolved["b/model-20261214"] == "Shared (b/model-20261214)"
    assert resolved["c/other"] == "Shared (2026-12-14)"
    assert resolved["d/missing-20260101"] == "d/missing-20260101"
    assert resolved["e/exact-20261214"] == "Exact"
    assert len(set(resolved.values())) == len(resolved)


def test_catalog_failure_keeps_report_and_falls_back_to_slug(monkeypatch):
    mock_client(monkeypatch, fail_catalog=True)

    rankings, warnings = fetch_rankings()

    assert rankings.day[0].name == rankings.day[0].model_permaslug
    assert warnings == ["OpenRouter model catalog unavailable; using model slugs (ConnectError)."]


def test_rankings_failure_is_reported_without_a_partial_report(monkeypatch):
    mock_client(monkeypatch, fail_day=True)

    with pytest.raises(
        RuntimeError, match=r"OpenRouter day rankings request failed \(ConnectError\)"
    ):
        fetch_rankings()


def test_latest_bucket_uses_standard_only_and_sorts_before_limiting():
    latest = [
        {
            "date": "2026-12-27 00:00:00",
            "variant": "standard",
            "model_permaslug": f"model/{index}-20261201",
            "rankingMetricValue": index,
            "change": None,
        }
        for index in range(12)
    ]
    payload = {
        "data": [
            {
                "date": "2026-12-25 00:00:00",
                "variant": "standard",
                "model_permaslug": "old/model-20261201",
                "rankingMetricValue": 100,
                "change": None,
            },
            *latest,
            {
                "date": "2026-12-27 00:00:00",
                "variant": "batch",
                "model_permaslug": "batch/model-20261201",
                "rankingMetricValue": 999,
                "change": None,
            },
        ]
    }

    snapshot, ranked = _top_ten(payload, {})

    assert snapshot == "2026-12-27 00:00:00"
    assert [row.tokens for row in ranked] == list(range(11, 1, -1))


def test_data_report_build_render_and_review_keep_snapshot_dates(monkeypatch, tmp_path):
    from ai_dash import pipeline

    names = _catalog_names(fixture("openrouter_model_catalog.json"))
    day_snapshot, day = _top_ten(fixture("openrouter_rankings_day.json"), names)
    week_snapshot, week = _top_ten(fixture("openrouter_rankings_week.json"), names)
    monkeypatch.setattr(
        pipeline,
        "datetime",
        type(
            "FrozenDateTime",
            (),
            {"now": staticmethod(lambda tz: datetime(2026, 12, 27, 19, 45, tzinfo=UTC))},
        ),
    )
    monkeypatch.setattr(
        pipeline,
        "fetch_rankings",
        lambda: (
            OpenRouterRankings(
                day_snapshot=day_snapshot,
                week_snapshot=week_snapshot,
                day=day,
                week=week,
            ),
            [],
        ),
    )
    configured = load_reports(ROOT / "config/reports.yaml")
    base = Settings(sources=[])
    settings = select_report(base, configured, "openrouter_rankings")
    assert settings.report_kind == "openrouter_rankings" and not settings.sources

    artifact = build(settings, object(), Path("unused"))
    message = render(artifact, "Europe/Berlin")[0]
    review = selection_review(artifact)

    assert "day: 2026-12-27 19:00:00" in message
    assert "week: 2026-12-26 00:00:00" in message
    assert "Top models — today" in message and "Top models — this week" in message
    assert "110.2T tokens · +12.2%" in message
    assert message.count("DeepSeek: DeepSeek V4.1 Flash 1214") == 2
    assert message.count("DeepSeek: DeepSeek V4.1 Flash 1017") == 2
    assert message.count("tokens") == 20
    assert "-49.1%" in message and "new" in message
    assert format_tokens(18132177348412) == "18.1T"
    assert format_change(None) == "new"
    assert review["report_data"]["week_snapshot"] == "2026-12-26 00:00:00"
    assert review["items"][0]["reasons"] == ["OpenRouter day ranking position 1."]
    assert "Data report snapshots" in render_review(review)
    assert artifact.traces == [] and artifact.no_llm
