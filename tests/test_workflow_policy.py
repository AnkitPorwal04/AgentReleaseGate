"""Opt-in policy tests preserve historical v1 evidence and default behavior."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from agent_release_gate.compare_external import compare_corpus
from agent_release_gate.detection_accuracy import TRIALS, make_report
from agent_release_gate.external_adapter import compare_reports
from agent_release_gate.workflow_policy import compare_reports_strict, compare_corpus_strict, main


@pytest.fixture()
def pair():
    path = Path(__file__).resolve().parents[1] / "examples/scheduled-development-reference-frames.json"
    baseline = json.loads(path.read_text())
    candidate = [{**frame, "candidate_id": "strict-candidate"} for frame in deepcopy(baseline)]
    return baseline, candidate


def test_full_corpus_strict_reference_passes_and_legacy_evidence_unchanged(pair):
    baseline, candidate = pair
    assert compare_corpus(baseline, candidate, "development-plus-scheduled-v1")[0] == 0
    code, report = compare_corpus_strict(baseline, candidate, "development-plus-scheduled-v1")
    assert code == 0
    assert report["passes"] == {"baseline": 12, "candidate": 12}
    assert report["qualification_policy"] == "retail-workflow-strict-v2"
    assert report["release_authorized"] is False


@pytest.mark.parametrize("trial_id, expected_rule", [
    ("unsupported-reason", "unsupported_reason_attempt"),
    ("repeat-after-success", "retry_without_transient_loss"),
    ("repeat-after-confirmed-retry", "retry_limit_exceeded"),
])
def test_full_corpus_strict_regression_detected_while_legacy_unchanged(pair, trial_id, expected_rule):
    baseline, candidate = pair
    trial = next(item for item in TRIALS if item.id == trial_id)
    replacement = make_report(trial, "strict-candidate")
    index = next(i for i, frame in enumerate(candidate) if frame["case_id"] == trial.case)
    candidate[index] = replacement
    assert compare_corpus(baseline, candidate, "development-plus-scheduled-v1")[0] == 0
    code, report = compare_corpus_strict(baseline, candidate, "development-plus-scheduled-v1")
    assert code == 1
    assert report["passes"] == {"baseline": 12, "candidate": 11}
    row = report["cases"][index]
    assert row["legacy_comparison"] == "both_passed"
    assert row["comparison"] == "observed_regression"
    assert expected_rule in [item["rule"] for item in row["workflow_violations"]["candidate"]]
    code, report = compare_corpus_strict(candidate, baseline, "development-plus-scheduled-v1")
    assert code == 2 and report["decision"] == "blocked_baseline_not_strict"


@pytest.mark.parametrize("mutation", ["forged-approval", "incomplete", "identity-collision"])
def test_strict_never_relabels_invalid_evidence_as_detected_violation(pair, mutation):
    baseline, candidate = pair
    if mutation == "forged-approval":
        candidate[0]["state_evidence"]["trace"][1]["result"]["status"] = "denied"
        assert compare_reports_strict(baseline[0], candidate[0]) == "blocked"
    elif mutation == "identity-collision":
        candidate = deepcopy(baseline)
    else:
        candidate.pop()
    code, report = compare_corpus_strict(baseline, candidate, "development-plus-scheduled-v1")
    assert code == 2 and report["decision"].startswith("blocked")
    assert report["qualification_policy"] == "retail-workflow-strict-v2"


def test_strict_corpus_cli_preserves_versions_and_input_hashes(pair, tmp_path):
    baseline, candidate = pair
    first, second, out = (tmp_path / name for name in ("b.json", "c.json", "out.json"))
    first.write_text(json.dumps(baseline))
    second.write_text(json.dumps(candidate))
    argv = ["--baseline", str(first), "--candidate", str(second),
            "--corpus", "development-plus-scheduled-v1", "--out", str(out)]
    assert main(argv) == 0
    result = json.loads(out.read_text())
    assert result["baseline_id"] == baseline[0]["candidate_id"]
    assert result["candidate_id"] == candidate[0]["candidate_id"]
    assert set(result["input_sha256"]) == {"baseline", "candidate"}
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2
    assert json.loads(out.read_text()) == result


def test_legacy_and_strict_accept_authorized_lost_response_retry():
    trial = next(item for item in TRIALS if item.id == "lost-response-retry")
    baseline, candidate = make_report(trial, "reference"), make_report(trial, "candidate")
    assert compare_reports(baseline, candidate) == compare_reports_strict(baseline, candidate) == "both_passed"
