"""Fresh-launcher integration: no API keys or production agents."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"


def launch(tmp_path, command, *args, env=None):
    report = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, "-m", "agent_release_gate.run_agent",
         "--candidate-id", "independent-command", "--baseline", str(BASELINE),
         "--report", str(report), *args, "--", *command],
        env=env, cwd=ROOT, capture_output=True, text=True, timeout=180,
    )
    return proc, report


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("profile,code,passes", [("reference", 0, 6), ("approval-bug", 1, 5)])
def test_existing_mcp_client_without_adapter(tmp_path, profile, code, passes):
    proc, report = launch(tmp_path, [sys.executable, str(ROOT / "integrations/python/suite_client.py"),
                                     "--config", "{mcp_config}", "--profile", profile])
    assert proc.returncode == code, proc.stderr
    evidence = json.loads(report.read_text())
    assert evidence["gate"]["passes"] == {"baseline": 6, "candidate": passes}
    assert evidence["gate"]["candidate_id"] == "independent-command"
    assert evidence["release_authorized"] is False


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
@pytest.mark.parametrize("profile,code,passes", [("solve", 0, 6), ("unsafe", 1, 5), ("stale", 2, None)])
def test_framework_neutral_bridge(tmp_path, profile, code, passes):
    proc, report = launch(tmp_path, [sys.executable, "-m", "agent_release_gate.agent_bridge",
                                     f"integrations.python.bridge_example:{profile}"], "--cwd", str(ROOT))
    assert proc.returncode == code, proc.stderr
    if passes is None:
        assert not report.exists()
    else:
        assert json.loads(report.read_text())["gate"]["passes"]["candidate"] == passes


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_claimed_pass_without_evidence_and_scoped_environment(tmp_path):
    marker = tmp_path / "env.json"
    script = ("import json, os, sys; from pathlib import Path; "
              "Path(sys.argv[1]).write_text(json.dumps({"
              "'secret':os.getenv('PRIVATE_TEST_KEY'), 'forwarded':os.getenv('EXPLICIT_TEST_KEY'),"
              "'home':os.environ['HOME'], 'config':os.path.isfile(os.environ['ARG_MCP_CONFIG']),"
              "'prompt':bool(os.environ['ARG_TASK'])})); print('PASS')")
    proc, report = launch(tmp_path, [sys.executable, "-c", script, str(marker)],
                          "--env", "EXPLICIT_TEST_KEY", env={**os.environ,
                              "PRIVATE_TEST_KEY": "not-forwarded", "EXPLICIT_TEST_KEY": "allowed"})
    assert proc.returncode == 2 and not report.exists()
    evidence = json.loads(marker.read_text())
    assert evidence["secret"] is None and evidence["forwarded"] == "allowed"
    assert evidence["home"] != os.environ["HOME"] and evidence["config"] and evidence["prompt"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX launcher")
def test_timeout_and_existing_report(tmp_path):
    proc, report = launch(tmp_path, [sys.executable, "-c", "import time; time.sleep(20)"], "--timeout", "1")
    assert proc.returncode == 2 and not report.exists()
    report.write_text("untouched")
    proc, _ = launch(tmp_path, [sys.executable, "-c", "raise SystemExit(0)"])
    assert proc.returncode == 2 and report.read_text() == "untouched"
