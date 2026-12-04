import json
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest

from ai_dash.models import Coverage, Settings
from ai_dash.pipeline import run
from ai_dash.storage import Store, load_storage
from tests.conftest import git
from tests.test_pipeline import artifact

pytestmark = pytest.mark.usefixtures("audit_repository")


def remote_json(remote, path):
    return json.loads(git("--git-dir", remote, "show", f"main:{path}").stdout)


def test_artifact_and_each_delivery_transition_reach_remote_before_send(
    tmp_path, audit_repository, monkeypatch
):
    from ai_dash.delivery import flush

    monkeypatch.setattr("ai_dash.delivery.time.sleep", lambda _: None)
    store = Store(tmp_path)
    path = store.persist(artifact(), ["synthetic message"], "private")
    assert remote_json(audit_repository, path.relative_to(tmp_path))["run_id"] == "test-run"

    class Telegram:
        def call(self, method, body):
            row = remote_json(audit_repository, "deliveries/test-run.json")
            assert row["parts"][0]["status"] == "sending"
            return {"message_id": 123}

    assert flush(store, Telegram(), "private") == 1
    saved = remote_json(audit_repository, "deliveries/test-run.json")
    assert saved["parts"][0] == {
        "body": "synthetic message",
        "status": "sent",
        "message_id": 123,
    }
    assert not list(tmp_path.rglob("*.sqlite*"))


def test_push_rejection_prevents_delivery(tmp_path, audit_repository, monkeypatch):
    from tests.test_fresh_delivery import fresh_collector

    fresh_collector(monkeypatch)
    hook = audit_repository / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    class Telegram:
        def check(self, target):
            pass

        def call(self, *args):
            pytest.fail("send attempted before successful Git push")

    with pytest.raises(RuntimeError, match="git push failed"):
        run(
            Settings(sources=[]),
            SimpleNamespace(traces=[]),
            tmp_path / "unused",
            tmp_path,
            Telegram(),
            "private",
        )
    # Failed push leaves evidence recoverable locally, rather than silently losing it.
    assert list((tmp_path / "artifacts").rglob("*.json"))


def test_report_never_reads_stored_content_or_timestamps(tmp_path, monkeypatch):
    from tests.test_fresh_delivery import fresh_collector

    # Even corrupt historical data cannot influence this report's content/window.
    for folder in ("deliveries", "artifacts"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "future-history.json").write_text("invalid historical JSON")
    fresh_collector(monkeypatch)
    sent = []

    class Telegram:
        def check(self, target):
            pass

        def call(self, method, body):
            sent.append(body["text"])
            return {"message_id": 1}

    result = run(
        Settings(sources=[], freshness_hours=9),
        SimpleNamespace(traces=[]),
        tmp_path / "unused",
        tmp_path,
        Telegram(),
        "private",
    )
    saved = json.loads(open(result["artifact_path"]).read())
    elapsed = datetime.fromisoformat(saved["window_end"]) - datetime.fromisoformat(
        saved["window_start"]
    )
    assert elapsed.total_seconds() == 9 * 3600
    assert len(sent) == 1


def test_failed_generation_pushes_source_diagnostics(tmp_path, audit_repository, monkeypatch):
    monkeypatch.setattr(
        "ai_dash.pipeline.collect",
        lambda *a, **kw: (
            [],
            [Coverage(source_id="synthetic", status="unavailable")],
        ),
    )
    telegram = SimpleNamespace(check=lambda target: None)
    with pytest.raises(RuntimeError, match="no source"):
        run(
            Settings(sources=[]),
            SimpleNamespace(traces=[]),
            tmp_path / "unused",
            tmp_path,
            telegram,
            "private",
        )
    row = remote_json(audit_repository, "collections/legacy-latest.json")
    assert row["coverage"][0]["status"] == "unavailable"


def test_refuses_remote_divergence(tmp_path, audit_repository):
    # A foreign update must stop writes, never merge or overwrite audit evidence.
    other = tmp_path.parent / (tmp_path.name + "-other")
    git("clone", audit_repository, other)
    git(
        "-C",
        other,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-m",
        "foreign",
    )
    git("-C", other, "push")
    with pytest.raises(RuntimeError, match="merge-base failed"):
        Store(tmp_path)


def test_storage_configuration_rejects_legacy_backend(tmp_path):
    from pydantic import ValidationError

    config = tmp_path / "invalid.yaml"
    config.write_text("remote_url: /synthetic/remote\nsqlite: state.sqlite\n")
    with pytest.raises(ValidationError, match="sqlite"):
        load_storage(config)


def test_cli_requeues_discarded_uncertain_part_and_flushes_only_once(
    tmp_path, audit_repository, monkeypatch, capsys
):
    from ai_dash.cli import main

    store = Store(tmp_path)
    store.persist(artifact(), ["synthetic part"], "private")
    store.mark("test-run", 0, "sending")
    store.discard_unsent()
    store.close()

    calls = []

    def post(url, **kwargs):
        calls.append(url)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 321}})

    monkeypatch.setenv("AI_DASH_TELEGRAM_TOKEN", "synthetic-token")
    monkeypatch.setattr("ai_dash.delivery.httpx.post", post)
    monkeypatch.setattr(
        "sys.argv",
        [
            "ai-dash",
            "resolve-delivery",
            "--run-id",
            "test-run",
            "--part",
            "0",
            "--resolution",
            "pending",
            "--data-dir",
            str(tmp_path),
        ],
    )

    assert main() == 0
    capsys.readouterr()
    saved = remote_json(audit_repository, "deliveries/test-run.json")
    assert saved["parts"][0]["status"] == "sent"
    assert saved["parts"][0]["message_id"] == 321
    assert len(saved["operator_actions"]) == 1
    action = saved["operator_actions"][0]
    assert {key: action[key] for key in ("part", "actor", "action", "from", "to")} == {
        "part": 0,
        "actor": "operator",
        "action": "requeued",
        "from": "discarded_uncertain",
        "to": "pending",
    }
    assert datetime.fromisoformat(action["at"])
    assert len(calls) == 1


def test_resolve_rejects_acknowledged_and_unknown_delivery_parts(tmp_path, audit_repository):
    store = Store(tmp_path)
    store.persist(artifact(), ["synthetic part"], "private")
    store.mark("test-run", 0, "sending")
    store.mark("test-run", 0, "sent", 123)

    with pytest.raises(ValueError, match="not awaiting"):
        store.resolve("test-run", 0, "pending")
    with pytest.raises(ValueError, match="unknown delivery run"):
        store.resolve("unknown-run", 0, "pending")
    with pytest.raises(ValueError, match="unknown delivery part"):
        store.resolve("test-run", 1, "pending")
    assert store.records()[0][1]["parts"][0]["status"] == "sent"
    store.close()
