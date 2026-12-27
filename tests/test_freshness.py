import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from ai_dash.models import Coverage, Item, Story, load_settings
from ai_dash.pipeline import build
from ai_dash.reports import load_reports, select_report

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 10, 15, tzinfo=UTC)
PUBLISHER_DATE = NOW - timedelta(hours=2)


def research_settings():
    return select_report(
        load_settings(ROOT / "config/sources.yaml"),
        load_reports(ROOT / "config/reports.yaml"),
        "research_oss",
        now=NOW,
    )


def candidate(url, *, date_basis="submission", source_id="aggregator-hacker-news", text=""):
    return Item(
        id="item-1",
        title="A current AI project update",
        url=url,
        published_at=NOW - timedelta(hours=1),
        source_id=source_id,
        source="Hacker News",
        category="Discovery",
        priority="P1",
        text=text,
        date_basis=date_basis,
    )


def freeze_pipeline_time(monkeypatch):
    from ai_dash import pipeline

    class FrozenDateTime:
        @staticmethod
        def now(tz):
            return NOW

    monkeypatch.setattr(pipeline, "datetime", FrozenDateTime)


def collect_one(monkeypatch, item):
    monkeypatch.setattr(
        "ai_dash.pipeline.collect",
        lambda *args, **kwargs: (
            [item],
            [Coverage(source_id=item.source_id, status="ok", items=1, fresh=1)],
        ),
    )


def mock_article(monkeypatch, html):
    monkeypatch.setattr(
        "ai_dash.content.public_client",
        lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, text=html)),
            **kwargs,
        ),
    )


def rank_all(monkeypatch):
    calls = []

    def rank(items, *args, **kwargs):
        calls.extend(items)
        return [Story(item=item, score=80, summary="A dated update.") for item in items]

    monkeypatch.setattr("ai_dash.pipeline.rank", rank)
    return calls


def test_hacker_news_timestamp_does_not_admit_a_bare_github_repository(monkeypatch, tmp_path):
    freeze_pipeline_time(monkeypatch)
    collect_one(
        monkeypatch,
        candidate("https://github.com/acme/project"),
    )
    mock_article(
        monkeypatch,
        '<article class="markdown-body"><p>'
        + "Evergreen repository description. " * 40
        + "</p></article>",
    )
    monkeypatch.setattr(
        "ai_dash.pipeline.rank",
        lambda *args, **kwargs: pytest.fail("undated repository reached ranking"),
    )

    artifact = build(research_settings(), SimpleNamespace(traces=[]), ROOT / "assets/prompt.md")

    assert artifact.candidates == []
    assert artifact.stories == []
    assert any(
        row["stage"] == "freshness" and row["status"] == "evergreen_landing_page"
        for row in artifact.selection_log
    )


@pytest.mark.parametrize(
    "url,html",
    [
        (
            "https://github.com/acme/project/releases/tag/v2.0",
            '<relative-time datetime="2026-12-10T13:00:00Z"></relative-time>'
            '<article class="markdown-body"><p>'
            + "A dated release with technical details. " * 40
            + "</p></article>",
        ),
        (
            "https://huggingface.co/acme/model/commit/1234567",
            '<relative-time datetime="2026-12-10T13:00:00Z"></relative-time>'
            "<article><p>" + "A dated model-card revision with details. " * 40 + "</p></article>",
        ),
        (
            "https://example.org/blog/current-research",
            '<article><meta property="article:published_time" '
            'content="2026-12-10T13:00:00Z"><p>'
            + "A dated research article with technical details. " * 40
            + "</p></article>",
        ),
    ],
)
def test_dated_release_and_blog_posts_reach_ranking(monkeypatch, url, html):
    freeze_pipeline_time(monkeypatch)
    item = candidate(url)
    collect_one(monkeypatch, item)
    mock_article(monkeypatch, html)
    ranked = rank_all(monkeypatch)

    artifact = build(research_settings(), SimpleNamespace(traces=[]), ROOT / "assets/prompt.md")

    assert len(ranked) == len(artifact.candidates) == len(artifact.stories) == 1
    assert ranked[0].date_basis == "publication"
    assert ranked[0].published_at == PUBLISHER_DATE


@pytest.mark.parametrize(
    "url,source_id",
    [
        (
            "https://github.com/acme/project/commit/abcdef1234567890",
            "discovery-github-trending",
        ),
        (
            "https://huggingface.co/acme/model/commit/abcdef1234567890",
            "discovery-hugging-face-trending-models",
        ),
    ],
)
def test_dated_repository_commit_reaches_ranking(monkeypatch, url, source_id):
    freeze_pipeline_time(monkeypatch)
    item = candidate(
        url,
        date_basis="repository_update",
        source_id=source_id,
    )
    collect_one(monkeypatch, item)
    mock_article(
        monkeypatch,
        '<relative-time datetime="2026-12-10T13:00:00Z"></relative-time>'
        '<article class="markdown-body"><p>'
        + "A dated commit with implementation details. " * 40
        + "</p></article>",
    )
    ranked = rank_all(monkeypatch)

    artifact = build(research_settings(), SimpleNamespace(traces=[]), ROOT / "assets/prompt.md")

    assert len(ranked) == len(artifact.candidates) == 1
    assert ranked[0].url == item.url
    assert ranked[0].date_basis == "repository_update"
    assert ranked[0].published_at == PUBLISHER_DATE


def test_huggingface_model_card_landing_page_is_rejected(monkeypatch):
    freeze_pipeline_time(monkeypatch)
    item = candidate(
        "https://huggingface.co/acme/model",
        date_basis="repository_update",
        source_id="discovery-hugging-face-trending-models",
    )
    collect_one(monkeypatch, item)
    mock_article(
        monkeypatch,
        '<article><meta name="date" content="2026-12-10T13:00:00Z">'
        + "<p>"
        + "Evergreen model-card description. " * 40
        + "</p></article>",
    )
    monkeypatch.setattr(
        "ai_dash.pipeline.rank",
        lambda *args, **kwargs: pytest.fail("evergreen model card reached ranking"),
    )

    artifact = build(research_settings(), SimpleNamespace(traces=[]), ROOT / "assets/prompt.md")

    assert artifact.candidates == []
    assert any(
        row["stage"] == "freshness" and row["status"] == "evergreen_landing_page"
        for row in artifact.selection_log
    )


def test_all_filtered_candidates_complete_quietly_without_delivery(
    monkeypatch, tmp_path, audit_repository
):
    from ai_dash.pipeline import run
    from ai_dash.storage import StorageConfig, inspect_status

    freeze_pipeline_time(monkeypatch)
    collect_one(
        monkeypatch,
        candidate("https://github.com/acme/project"),
    )
    mock_article(
        monkeypatch,
        '<article class="markdown-body"><p>'
        + "Evergreen repository description. " * 40
        + "</p></article>",
    )
    monkeypatch.setattr(
        "ai_dash.pipeline.rank",
        lambda *args, **kwargs: pytest.fail("filtered candidate reached ranking"),
    )

    class Telegram:
        def check(self, destination):
            pass

        def call(self, method, data):
            pytest.fail("quiet edition attempted Telegram delivery")

    result = run(
        research_settings(),
        SimpleNamespace(traces=[]),
        ROOT / "assets/prompt.md",
        tmp_path,
        Telegram(),
        "@synthetic",
        storage_config=StorageConfig(remote_url=str(audit_repository), path=tmp_path),
    )

    artifact = json.loads(Path(result["artifact_path"]).read_text())
    review = json.loads(Path(result["review_path"]).with_suffix(".json").read_text())
    status = inspect_status(tmp_path)["reports"]["research_oss"]
    assert result["messages_sent"] == 0
    assert artifact["stories"] == [] and artifact["stats"]["selected"] == 0
    assert artifact["stats"]["candidates_freshness_rejected"] == 1
    assert any(
        row["stage"] == "freshness" and row["status"] == "evergreen_landing_page"
        for row in artifact["selection_log"]
    )
    assert review["counts"] == {"evergreen_landing_page": 1}
    assert status["selection_outcome"] == "no_qualifying_stories"
    assert status["delivery"]["outcome"] == "not_required"


def test_editorial_reports_except_youtube_require_dated_content():
    reports = load_reports(ROOT / "config/reports.yaml")

    editorial_reports = [report for report in reports.reports if report.report_kind == "editorial"]
    assert all(
        report.require_dated_content for report in editorial_reports if report.id != "youtube"
    )
    assert all(not report.send_empty for report in editorial_reports if report.id != "youtube")
    youtube = select_report(
        load_settings(ROOT / "config/sources.yaml"),
        reports,
        "youtube",
        now=NOW,
    )
    assert not youtube.require_dated_content


def test_youtube_video_path_is_unaffected_by_dated_content_policy(monkeypatch):
    from ai_dash import pipeline

    freeze_pipeline_time(monkeypatch)
    youtube = select_report(
        load_settings(ROOT / "config/sources.yaml"),
        load_reports(ROOT / "config/reports.yaml"),
        "youtube",
        now=NOW,
    )
    video = Item(
        id="video-1",
        title="A new video",
        url="https://www.youtube.com/watch?v=video123",
        published_at=NOW - timedelta(hours=1),
        source_id="youtube-channels",
        source="Fixture Channel",
        category="YouTube",
        priority="P1",
    )
    monkeypatch.setattr(
        pipeline,
        "collect",
        lambda *args, **kwargs: (
            [video],
            [Coverage(source_id="youtube-channels", status="ok", items=1, fresh=1)],
        ),
    )
    monkeypatch.setattr(
        pipeline, "hydrate", lambda *args, **kwargs: pytest.fail("YouTube must not hydrate")
    )
    monkeypatch.setattr(
        pipeline, "rank", lambda *args, **kwargs: pytest.fail("YouTube must not rank")
    )

    artifact = build(youtube, SimpleNamespace(traces=[]), ROOT / "assets/prompt.md")

    assert [story.item.url for story in artifact.stories] == [
        "https://youtube.com/watch?v=video123"
    ]
    assert artifact.selection_log == []
