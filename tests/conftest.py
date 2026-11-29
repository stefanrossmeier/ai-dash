import subprocess

import pytest
import yaml


def git(*args):
    return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True)


@pytest.fixture
def audit_repository(tmp_path, monkeypatch):
    remote = tmp_path.parent / (tmp_path.name + "-remote.git")
    git("init", "--bare", "--initial-branch=main", remote)
    git("init", "--initial-branch=main", tmp_path)
    git("-C", tmp_path, "config", "user.name", "Synthetic Tests")
    git("-C", tmp_path, "config", "user.email", "tests@example.invalid")
    git("-C", tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / ".gitignore").write_text("pipeline.lock\n")
    git("-C", tmp_path, "add", ".gitignore")
    git("-C", tmp_path, "commit", "-m", "test repository")
    git("-C", tmp_path, "push", remote, "HEAD:main")
    config = tmp_path.parent / (tmp_path.name + "-storage.yaml")
    config.write_text(yaml.safe_dump({"remote_url": str(remote), "path": str(tmp_path)}))
    monkeypatch.setenv("AI_DASH_STORAGE_CONFIG", str(config))
    return remote
