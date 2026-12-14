import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-worker-pids.sh"


@pytest.mark.parametrize(
    ("current", "maximum", "zombies", "healthy"),
    [
        (799, 1000, 0, True),
        (800, 1000, 50, True),
        (801, 1000, 0, False),
        (100, 1000, 51, False),
    ],
)
def test_worker_pid_thresholds(tmp_path, current, maximum, zombies, healthy):
    cgroup = tmp_path / "cgroup"
    proc = tmp_path / "proc"
    cgroup.mkdir()
    proc.mkdir()
    (cgroup / "pids.current").write_text(f"{current}\n")
    (cgroup / "pids.max").write_text(f"{maximum}\n")
    for pid in range(1, zombies + 2):
        process = proc / str(pid)
        process.mkdir()
        state = "Z" if pid <= zombies else "S"
        (process / "stat").write_text(f"{pid} (job with spaces) {state} 0\n")

    result = subprocess.run(
        ["sh", str(SCRIPT), str(cgroup), str(proc)], capture_output=True, text=True, check=False
    )
    assert (result.returncode == 0) is healthy
    assert f"pids={current}/{maximum} zombies={zombies}" in result.stdout


@pytest.mark.parametrize("maximum", ["max", "0", "bad"])
def test_worker_pid_check_rejects_unusable_limit(tmp_path, maximum):
    (tmp_path / "pids.current").write_text("1\n")
    (tmp_path / "pids.max").write_text(f"{maximum}\n")
    result = subprocess.run(
        ["sh", str(SCRIPT), str(tmp_path), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stderr


def test_worker_pid_check_rejects_missing_process_data(tmp_path):
    (tmp_path / "pids.current").write_text("1\n")
    (tmp_path / "pids.max").write_text("1000\n")
    result = subprocess.run(
        ["sh", str(SCRIPT), str(tmp_path), str(tmp_path / "missing")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "cannot inspect process states" in result.stderr
