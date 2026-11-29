"""Clone the configured private audit sink; never import legacy application data."""

import os
import shlex
import subprocess
from pathlib import Path

import yaml

root = Path(__file__).resolve().parents[1]
config = yaml.safe_load(
    Path(os.getenv("AI_DASH_STORAGE_CONFIG", root / "config/storage.yaml")).read_text()
)
path = Path(os.getenv("AI_DASH_DATA_SOURCE", config["path"])).resolve()
secrets = Path(os.getenv("AI_DASH_SECRETS_SOURCE", "/var/code/ai-dash-runtime/secrets"))
key = Path(os.getenv("AI_DASH_DATA_REPO_KEY_SOURCE", secrets / "data_repo_deploy_key"))
hosts = Path(os.getenv("AI_DASH_DATA_REPO_HOSTS_SOURCE", secrets / "github_known_hosts"))
if not key.is_file() or not hosts.is_file():
    raise SystemExit("Provision the backing repository deploy key and pinned known-hosts file")
if not (path / ".git").exists():
    if path.exists() and any(path.iterdir()):
        raise SystemExit("Backing path is not an empty Git checkout; retire legacy data explicitly")
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": shlex.join(
            [
                "ssh",
                "-i",
                str(key),
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                f"UserKnownHostsFile={hosts}",
            ]
        ),
    }
    result = subprocess.run(
        ["git", "clone", "--branch", config["branch"], "--", config["remote_url"], str(path)],
        env=env,
        capture_output=True,
        timeout=90,
    )
    if result.returncode:
        raise SystemExit("Could not clone backing repository; check deploy-key access")
exclude = path / ".git/info/exclude"
with exclude.open("a") as stream:
    stream.write("\n/pipeline.lock\n")
print("Backing repository checkout ready")
