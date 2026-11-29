import json
from pathlib import Path

import pytest

from ai_dash.content import article_evidence
from ai_dash.models import load_settings
from ai_dash.processing import rank
from ai_dash.ranking import rejection_reasons, selection_score
from ai_dash.reports import load_reports, select_report
from tests.ranking_helpers import FakeImpactRanker
from tests.test_impact_ranking import decision
from tests.test_news_repairs import item

ROOT = Path(__file__).resolve().parents[1]


def research_settings():
    return select_report(
        load_settings(ROOT / "config/sources.yaml"),
        load_reports(ROOT / "config/reports.yaml"),
        "research_oss",
    )


def test_useful_specialist_discovery_is_eligible_without_industry_wide_impact():
    scoped = decision(
        rank_score=70, impact=45, breadth=25, novelty=40, quality=60, tier=2, change_type="other"
    )
    settings = research_settings()
    assert selection_score(scoped, settings) == 60
    assert rejection_reasons(scoped, settings) == []
    default = load_settings(ROOT / "config/sources.yaml")
    assert {"low_tier", "low_impact", "narrow_breadth"} <= set(rejection_reasons(scoped, default))


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"change_type": "routine_update"}, "routine_update"),
        ({"quality": 10}, "weak_evidence"),
        ({"novelty": 5}, "low_novelty"),
        ({"tier": 1}, "low_tier"),
        ({"impact": 5}, "low_impact"),
    ],
)
def test_discovery_policy_still_rejects_noise_and_empty_claims(changes, reason):
    assert reason in rejection_reasons(decision(**changes), research_settings())


def test_github_readme_wins_over_larger_navigation_and_file_tree():
    html = "<main><div>Star Fork Notifications File tree " * 200
    html += '<article class="markdown-body"><h1>Local browser agent</h1>'
    html += "<p>Runs offline using local models, supports forms and has reproducible examples.</p>"
    html += "</article><div>Contributors Languages</div></main>"
    evidence, date = article_evidence(html)
    assert "Runs offline" in evidence and "reproducible examples" in evidence
    assert "Notifications" not in evidence and "File tree" not in evidence
    assert date is None


def test_research_ranking_logs_exact_input_and_preserves_date_basis():
    settings = research_settings()
    gateway = FakeImpactRanker(score=65)
    candidate = item(category="Discovery", date_basis="repository_update")
    audit = []
    result = rank(
        [candidate], settings, gateway, ROOT / "assets/research-editorial.md", audit=audit
    )
    assert len(result) == 1
    request = next(c for c in gateway.calls if c["purpose"] == "ai-news-ranking")
    row = next(r for r in audit if r["stage"] == "ranking")
    assert row["model_input"] == json.loads(request["messages"][1]["content"])["candidates"][0]
    assert row["policy"] == "research-discovery-v1"
    summary = next(c for c in gateway.calls if c["purpose"] == "ai-news-summaries")
    assert "not proof of a new" in summary["messages"][0]["content"]
    assert result[0].item.date_basis == "repository_update"
