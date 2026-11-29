import json

import pytest

from ai_dash.audit import inspect_review, render_review, selection_review
from ai_dash.models import Story
from ai_dash.storage import Store, exclusive
from tests.test_news_repairs import item
from tests.test_pipeline import artifact


def reviewed_artifact():
    items = [item(n) for n in range(7)]
    return artifact().model_copy(
        update={
            "review_items": items,
            "candidates": items[:6],
            "stories": [Story(item=items[0], score=70, summary="Useful specialist contribution.")],
            "selection_policy": {"id": "synthetic", "thresholds": {"min_score": 50}},
            "selection_log": [
                {
                    "stage": "ranking",
                    "id": items[0].id,
                    "score": 70,
                    "status": "qualified",
                    "reason": "Useful local workflow.",
                    "model_input": {"evidence": "Exact evidence"},
                },
                {
                    "stage": "ranking",
                    "id": items[1].id,
                    "score": 12,
                    "status": "rejected",
                    "reason": "No supported capability.",
                    "rejection_reasons": ["weak_evidence"],
                },
                {
                    "stage": "consolidation",
                    "id": items[2].id,
                    "status": "duplicate_event",
                    "representative": items[0].id,
                },
                {"stage": "selection", "id": items[3].id, "status": "paper_cap"},
                {"stage": "selection", "id": items[4].id, "status": "story_cap"},
                {"stage": "evidence", "id": items[5].id, "status": "insufficient_evidence"},
                {"stage": "hydration", "id": items[6].id, "status": "undated_link"},
            ],
        }
    )


def test_every_considered_candidate_has_one_final_explained_outcome():
    review = selection_review(reviewed_artifact())
    assert len(review["items"]) == 7
    assert {r["outcome"] for r in review["items"]} == {
        "selected",
        "rejected",
        "duplicate_event",
        "paper_cap",
        "story_cap",
        "insufficient_evidence",
        "missing_evidence",
    }
    assert all(r["reasons"] for r in review["items"])
    chosen = review["items"][0]
    assert chosen["model_reason"] == "Useful local workflow."
    assert chosen["model_input"]["evidence"] == "Exact evidence"
    duplicate = next(r for r in review["items"] if r["outcome"] == "duplicate_event")
    assert duplicate["representative"] == chosen["id"]
    markdown = render_review(review)
    assert "## Selected" in markdown and "## Not selected" in markdown
    assert "weak\\_evidence" in markdown and "No supported capability" in markdown
    assert "PRIVATE_DESTINATION" not in markdown


@pytest.mark.usefixtures("audit_repository")
def test_reviews_are_pushed_before_delivery_and_preview_cannot_replace_report_latest(
    tmp_path, audit_repository, monkeypatch, capsys
):
    from ai_dash.cli import main
    from tests.conftest import git

    store = Store(tmp_path)
    report = reviewed_artifact()
    store.persist(report, ["PRIVATE_BODY"], "PRIVATE_DESTINATION")
    location = "reviews/legacy/test-run.json"
    saved = json.loads(git("--git-dir", audit_repository, "show", "main:" + location).stdout)
    assert saved["counts"]["selected"] == 1
    assert "PRIVATE_BODY" not in json.dumps(saved)
    assert "PRIVATE_DESTINATION" not in json.dumps(saved)
    preview = report.model_copy(update={"run_id": "preview-run", "stories": []})
    store.persist_review(preview, kind="preview")
    assert json.loads((tmp_path / "reviews/legacy/latest.json").read_text())["run_id"] == "test-run"
    assert (
        json.loads((tmp_path / "reviews/legacy/previews/latest.json").read_text())["kind"]
        == "preview"
    )

    def forbidden(*args, **kwargs):
        pytest.fail("inspection attempted Git/network access")

    monkeypatch.setattr("ai_dash.storage.subprocess.run", forbidden)
    monkeypatch.setattr(
        "sys.argv",
        [
            "ai-dash",
            "review",
            "--report",
            "legacy",
            "--data-dir",
            str(tmp_path),
            "--format",
            "markdown",
        ],
    )
    with exclusive(tmp_path):
        assert main() == 0
    assert "## Not selected" in capsys.readouterr().out
    assert inspect_review(tmp_path, "legacy")["run_id"] == "test-run"


def test_review_escapes_untrusted_title_and_reason():
    report = reviewed_artifact()
    story = report.stories[0]
    updated = story.item.model_copy(update={"title": "[evil](url) | <script>bad</script>"})
    report.stories = [story.model_copy(update={"item": updated})]
    markdown = render_review(selection_review(report))
    assert "<script>" not in markdown
    assert "\\[evil\\]" in markdown
