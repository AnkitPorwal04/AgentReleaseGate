import json
from pathlib import Path
import pytest
from agent_release_gate.release_plan import qualify, read_plan

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "integrations/deepagents/captures/mcp-suite"


def plan(tmp_path, report):
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"schema_version": 1, "release_id": "test-version", "packs": [
        {"id": "retail", "kind": "mcp-suite", "report": str(report), "baseline": str(CAPTURE / "reference.json")}] }))
    return p


def test_replay_real_suite_pass(tmp_path):
    code, result = qualify(plan(tmp_path, CAPTURE / "suite.json"))
    assert code == 0 and result["release_authorized"] is False
    assert result["packs"][0]["passes"] == {"baseline": 6, "candidate": 6}
    assert result["release_id_is_operator_declared"] is True


def test_missing_or_changed_suite_cannot_pass(tmp_path):
    p = plan(tmp_path, tmp_path / "absent.json")
    assert qualify(p)[0] == 2
    tampered = tmp_path / "tampered.json"
    obj = json.loads((CAPTURE / "suite.json").read_text())
    obj["candidate_reports"].pop()
    tampered.write_text(json.dumps(obj))
    assert qualify(plan(tmp_path, tampered))[0] == 2


def test_arbitrary_commands_not_supported(tmp_path):
    p = plan(tmp_path, CAPTURE / "suite.json")
    obj = json.loads(p.read_text())
    obj["packs"][0]["command"] = "run arbitrary shell"
    p.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        read_plan(p)
