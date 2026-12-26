"""Reconcile the visible walkthrough transcript with independently replayable artifacts."""
import json
from pathlib import Path
from agent_release_gate.suite_report import verify

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "integrations/deepagents/captures/scoped/reference.json"
CAPTURE = ROOT / "docs/site/assets/walkthrough.json"
data = json.loads(CAPTURE.read_text())
assert data["schema_version"] == 1
assert [r["profile"] for r in data["runs"]] == ["reference", "approval-bug"]
for run in data["runs"]:
    code, gate = verify(ROOT / "examples/reports/walkthrough" / (run["profile"] + ".json"), BASELINE)
    actual = [f"{gate['decision']}: {gate['passes']['candidate']}/{gate['case_count']} cases",
              *[f"  {row['case_id']}: {row['comparison']}" for row in gate["cases"]]]
    assert run["output"][:-1] == actual
    assert code == run["exit"] and run["decision"] == gate["decision"]
    assert run["candidate_passes"] == gate["passes"]["candidate"]
    assert gate["release_authorized"] is False
print("Walkthrough transcript matches both independently replayed reports.")
