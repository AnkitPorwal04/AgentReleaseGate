"""Operator configuration checks that need no external client."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from lifecycle import external_trial


ROOT = Path(__file__).resolve().parents[1]
VALID = {"candidate_id": "trial-1", "turn_timeout_s": 1, "suite_timeout_s": 10}


@pytest.mark.parametrize(
    "candidate, turn, suite", [("a", 1, 10), ("A" + "._-" * 21, 30, 300)]
)
def test_config_accepts_inclusive_limits(tmp_path, candidate, turn, suite):
    data = dict(candidate_id=candidate, turn_timeout_s=turn, suite_timeout_s=suite)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data))
    assert external_trial.config(path) == data


@pytest.mark.parametrize(
    "changes, message",
    [({"turn_timeout_s": value}, "turn timeout") for value in (0, 31, True, 1.5)]
    + [({"suite_timeout_s": value}, "suite timeout") for value in (9, 301, False, 10.5)]
    + [
        ({"candidate_id": value}, "candidate identity")
        for value in ("", "-agent", "two words", "a" * 65, 42)
    ]
    + [({"extra": True}, "exactly")],
)
def test_config_rejects_invalid_fields(tmp_path, changes, message):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({**VALID, **changes}))
    with pytest.raises(ValueError, match=message):
        external_trial.config(path)


def test_check_rejects_invalid_config_before_listening(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(dict(VALID, turn_timeout_s=True)))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "lifecycle.external_trial",
            "--check",
            "--config",
            str(path),
            "--socket",
            str(tmp_path / "s"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2
    assert "turn timeout" in result.stdout
    assert "ready:" not in result.stdout
    assert list(tmp_path.iterdir()) == [path]
