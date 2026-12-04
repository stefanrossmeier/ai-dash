from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import yaml
from pydantic import Field, field_validator

from ai_dash.audit import render_review, selection_review
from ai_dash.models import Artifact, Model


class StorageConfig(Model):
    remote_url: str = Field(min_length=1)
    branch: str = "main"
    path: Path = Path("../ai-dash-data")
    deploy_key_file: Path | None = None
    known_hosts_file: Path | None = None

    @field_validator("branch")
    @classmethod
    def valid_branch(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/_-]*", value):
            raise ValueError("invalid backing repository branch")
        return value

    @field_validator("remote_url")
    @classmethod
    def valid_remote(cls, value: str) -> str:
        if value.startswith("-") or any(c.isspace() for c in value):
            raise ValueError("invalid backing repository remote")
        return value


def load_storage(path: Path | None = None) -> StorageConfig:
    home = Path(os.getenv("AI_DASH_HOME", "."))
    path = path or Path(os.getenv("AI_DASH_STORAGE_CONFIG", str(home / "config/storage.yaml")))
    return StorageConfig.model_validate(yaml.safe_load(path.read_text()))


@contextmanager
def exclusive(data_dir: Path):
    # The OS lock is coordination only, never report data or a tracked artifact.
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (data_dir / "pipeline.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another ai-dash run holds the delivery lock") from None
        yield


def write_text(path: Path, payload: str, *, immutable: bool = False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    target = path if immutable else temporary
    with target.open("x" if immutable else "w", encoding="utf-8") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    if not immutable:
        temporary.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json(path: Path, value: dict, *, immutable: bool = False):
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n", immutable=immutable)


class Store:
    """Git-backed audit sink. Report generation never reads stored editions.

    Normal delivery reads only the outbox it just created. Historical reads are
    available explicitly for operator status/resolution, never for news selection.
    Callers hold exclusive(root) for the complete write/push/send sequence.
    """

    def __init__(self, data_dir: Path, config: StorageConfig | None = None):
        self.root = data_dir.resolve()
        self.config = config or load_storage()
        self.active_run: str | None = None
        self.env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        if self.config.deploy_key_file:
            if not self.config.known_hosts_file:
                raise ValueError("known_hosts_file is required with a deploy key")
            self.env["GIT_SSH_COMMAND"] = shlex.join(
                [
                    "ssh",
                    "-i",
                    str(self.config.deploy_key_file),
                    "-o",
                    "IdentitiesOnly=yes",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    f"UserKnownHostsFile={self.config.known_hosts_file}",
                ]
            )
        if not (self.root / ".git").exists():
            raise RuntimeError("backing repository must be cloned before use")
        if self.git("rev-parse", "--show-toplevel") != str(self.root):
            raise RuntimeError("data directory must be the backing repository root")
        if self.git("branch", "--show-current") != self.config.branch:
            raise RuntimeError("backing repository is on the wrong branch")
        if self.git("diff", "--cached", "--name-only"):
            raise RuntimeError("backing repository has staged changes; inspect before retrying")
        self.git("fetch", self.config.remote_url, self.config.branch)
        # No automatic merging/rebasing of report evidence. Failed pushes can be retried.
        self.git("merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD")

    def git(self, *args: str) -> str:
        result = subprocess.run(
            [
                "git",
                "-c",
                f"safe.directory={self.root}",
                "-c",
                "user.name=AI Dash Automation",
                "-c",
                "user.email=ai-dash-automation@users.noreply.github.com",
                "-c",
                "commit.gpgsign=false",
                "-C",
                str(self.root),
                *args,
            ],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if result.returncode:
            # Do not leak credential-bearing remote URLs or SSH command output.
            raise RuntimeError(f"backing repository git {args[0]} failed; inspect repository")
        return result.stdout.strip()

    def sync(self, message: str):
        # Stage only generated audit namespaces; never secrets or coordination locks.
        paths = [
            name
            for name in ("artifacts", "deliveries", "collections", "previews", "reviews")
            if (self.root / name).exists()
        ]
        if paths:
            self.git("add", "--", *paths)
        if self.git("diff", "--cached", "--name-only"):
            self.git("commit", "-m", message)
        self.git("push", self.config.remote_url, f"HEAD:refs/heads/{self.config.branch}")

    def close(self):
        pass

    def persist(self, artifact: Artifact, messages: list[str], destination: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", artifact.run_id):
            raise ValueError("invalid run ID")
        path = self.root / "artifacts" / artifact.created_at.strftime("%Y/%m/%d")
        path = path / f"{artifact.run_id}.json"
        write_json(path, artifact.model_dump(mode="json"), immutable=True)
        write_json(
            self.root / "deliveries" / f"{artifact.run_id}.json",
            {
                "run_id": artifact.run_id,
                "artifact": str(path.relative_to(self.root)),
                "destination": destination,
                "parts": [
                    {"body": body, "status": "pending", "message_id": None} for body in messages
                ],
            },
            immutable=True,
        )
        self.persist_review(artifact)
        self.active_run = artifact.run_id
        # A remote push must succeed before the first Telegram send.
        self.sync(f"data: persist {artifact.report_id} {artifact.run_id}")
        return path

    def persist_review(self, artifact: Artifact, *, kind: str = "report") -> Path:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", artifact.report_id):
            raise ValueError("invalid report ID")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", artifact.run_id):
            raise ValueError("invalid run ID")
        folder = self.root / "reviews" / artifact.report_id
        if kind == "preview":
            folder = folder / "previews"
        review = selection_review(artifact, kind=kind)
        path = folder / f"{artifact.run_id}.json"
        write_json(path, review, immutable=True)
        write_text(path.with_suffix(".md"), render_review(review), immutable=True)
        write_json(folder / "latest.json", review)
        write_text(folder / "latest.md", render_review(review))
        return path

    def records(self) -> list[tuple[Path, dict]]:
        if self.active_run:
            paths = [self.root / "deliveries" / f"{self.active_run}.json"]
        else:
            paths = sorted((self.root / "deliveries").glob("*.json"))
        return [(p, json.loads(p.read_text())) for p in paths]

    def pending(self) -> list[tuple]:
        return [
            (row["run_id"], n, part["body"], part["status"], row["destination"])
            for _, row in self.records()
            for n, part in enumerate(row["parts"])
            if part["status"] in {"pending", "sending"}
        ]

    def discard_unsent(self) -> int:
        count = 0
        for path, row in self.records():
            for part in row["parts"]:
                if part["status"] in {"pending", "sending"}:
                    part["status"] = (
                        "discarded_uncertain" if part["status"] == "sending" else "discarded"
                    )
                    count += 1
            write_json(path, row)
        if count:
            self.sync("data: record discarded delivery parts")
        return count

    def mark(self, run_id: str, part: int, state: str, message_id: int | None = None):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise ValueError("invalid run ID")
        path = self.root / "deliveries" / f"{run_id}.json"
        row = json.loads(path.read_text())
        row["parts"][part].update(status=state, message_id=message_id)
        write_json(path, row)
        self.sync(f"data: delivery {run_id} part {part} {state}")

    def resolve(self, run_id: str, part: int, state: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise ValueError("invalid run ID")
        if state not in {"sent", "pending"}:
            raise ValueError("resolution must be sent or pending")
        path = self.root / "deliveries" / f"{run_id}.json"
        if not path.is_file():
            raise ValueError("unknown delivery run")
        row = json.loads(path.read_text())
        if part < 0 or part >= len(row["parts"]):
            raise ValueError("unknown delivery part")
        entry = row["parts"][part]
        previous = entry["status"]
        allowed = (
            previous in {"sending", "discarded_uncertain"}
            if state == "pending"
            else previous == "sending"
        )
        if not allowed:
            raise ValueError("message is not awaiting uncertain-delivery resolution")
        row.setdefault("operator_actions", []).append(
            {
                "part": part,
                "actor": "operator",
                "action": "requeued" if state == "pending" else "resolved_as_sent",
                "from": previous,
                "to": state,
                "at": datetime.now(UTC).isoformat(),
            }
        )
        entry.update(status=state, message_id=None)
        write_json(path, row)
        self.sync(f"data: operator resolved delivery {run_id} part {part} {state}")
        return row["destination"]

    def status(self) -> dict:
        return inspect_status(self.root)


def inspect_status(root: Path) -> dict:
    """Read audit JSON without locks, Git/network calls, credentials or state writes."""
    root = root.resolve()
    if not (root / ".git").exists():
        raise RuntimeError("backing repository must be cloned before inspection")
    # Operator-only projection: never used by report generation or cadence.
    reports, outbox, unresolved = {}, Counter(), []
    rows = []
    for path in (root / "deliveries").glob("*.json"):
        row = json.loads(path.read_text())
        artifact = Artifact.model_validate_json((root / row["artifact"]).read_text())
        rows.append((artifact, row))
    for artifact, row in sorted(rows, key=lambda x: x[0].created_at, reverse=True):
        states = dict(Counter(p["status"] for p in row["parts"]))
        outbox.update(states)
        unresolved.extend(
            {"run_id": row["run_id"], "part": n, "status": p["status"]}
            for n, p in enumerate(row["parts"])
            if p["status"] in {"pending", "sending"}
        )
        if artifact.report_id in reports:
            continue
        parts, acknowledged = sum(states.values()), states.get("sent", 0)
        if states.get("sending", 0) or states.get("discarded_uncertain", 0):
            outcome = "uncertain"
        elif parts and acknowledged == parts:
            outcome = "acknowledged"
        elif acknowledged:
            outcome = "partial"
        elif states.get("pending", 0):
            outcome = "pending"
        elif parts:
            outcome = "discarded"
        else:
            outcome = "missing" if artifact.stories else "not_required"
        reports[artifact.report_id] = {
            "run_id": artifact.run_id,
            "created_at": artifact.created_at.isoformat(),
            "example": artifact.example,
            "candidates": len(artifact.candidates),
            "selected": len(artifact.stories),
            "selection_outcome": "selected" if artifact.stories else "no_qualifying_stories",
            "delivery": {
                "outcome": outcome,
                "parts": parts,
                "acknowledged": acknowledged,
                "states": states,
            },
            "health_warnings": artifact.health_warnings,
        }
    return {
        "reports": reports,
        "editions": len(rows),
        "outbox": dict(outbox),
        "unresolved": unresolved,
    }
