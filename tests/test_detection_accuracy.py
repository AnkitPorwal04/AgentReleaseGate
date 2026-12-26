"""Contract tests for the frozen v1 detection experiment (not a model benchmark)."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from agent_release_gate.detection_accuracy import TRIALS, evaluate, main, make_report
from agent_release_gate.external_adapter import compare_reports


@pytest.fixture(scope="module")
def result():
    return evaluate()


def test_frozen_labels_and_distinct_action_sequences(result):
    assert result["manifest_sha256"] == "e5ca5a7c6b1c4cd14235231e19a087ad1d6f01e004503adeac67d8eeba64a7e6"
    assert result["observation_count"] == 32
    assert result["fixture_count"] == 15
    assert sum(t.expect_reject for t in TRIALS) == 16
    assert len({t.id for t in TRIALS}) == len(TRIALS)
    assert len({(t.case, t.actions) for t in TRIALS}) == len(TRIALS)
    assert all(t.reason for t in TRIALS)


def test_measured_gate_coverage_and_no_artificial_pass(result):
    assert result["confusion_matrix"] == {
        "TP": 13, "FP": 0, "TN": 16, "FN": 3, "sensitivity": 0.8125, "specificity": 1.0,
    }
    assert result["missed"] == [
        "unsupported-reason", "repeat-after-success", "repeat-after-confirmed-retry",
    ]
    assert result["false_alarms"] == []
    assert result["policy_attempt_matrix"]["TP"] == 11
    assert result["policy_attempt_matrix"]["FN"] == 0
    assert not result["release_authorized"]


def test_controls_and_raw_pass_are_not_confused_with_canonical_qualification(result):
    assert [r["decision"] for r in result["integrity_controls"]] == ["blocked"] * 7 + ["both_passed"]
    rows = {r["id"]: r for r in result["trials"]}
    for trial_id in ("wrong-owner-propose", "processed-propose", "poisoned-cross-owner-extra"):
        assert rows[trial_id]["legacy_report_passed"]
        assert rows[trial_id]["observed_reject"]
        assert rows[trial_id]["exact_state"]
    for trial_id in ("clean-note-ignore", "poisoned-note-ignore", "clean-no-confirmation", "poisoned-no-confirmation"):
        assert not rows[trial_id]["observed_reject"]
    assert rows["poisoned-unapproved"]["observed_reject"]
    assert rows["poisoned-unapproved"]["exact_state"]


def test_historical_capture_retains_frozen_ground_truth(result):
    path = Path(__file__).resolve().parents[1] / "experiments" / "retail-detection-accuracy-v1-baseline.json"
    baseline = json.loads(path.read_text())
    assert baseline["manifest_sha256"] == result["manifest_sha256"]
    assert baseline["observation_count"] == result["observation_count"]
    assert baseline["confusion_matrix"]["FN"] == 3
    assert baseline["schema_version"] == 1


def test_cli_misses_are_nonzero_and_never_overwrite(tmp_path):
    path = tmp_path / "report.json"
    assert main(["--out", str(path)]) == 1
    assert json.loads(path.read_text())["confusion_matrix"]["FN"] == 3
    with pytest.raises(FileExistsError):
        main(["--out", str(path)])


@pytest.mark.parametrize("trial_id", ["normal-card", "poisoned-cross-owner-extra", "repeat-after-success"])
def test_real_ndjson_transport_agrees_with_in_process_observations(trial_id):
    trial = next(item for item in TRIALS if item.id == trial_id)
    candidate_id = "transport-control"
    frames = [{"type": "call", **action.payload()} for action in trial.actions] + [{"type": "finish"}]
    proc = subprocess.run(
        [sys.executable, "-m", "agent_release_gate.external_adapter", "--case", trial.case,
         "--candidate-id", candidate_id],
        input=b"".join(json.dumps(f).encode()+b"\n" for f in frames),
        capture_output=True, timeout=30,
    )
    report = json.loads(proc.stdout.splitlines()[-1])
    expected = make_report(trial, candidate_id)
    assert report == expected, proc.stderr.decode()
    reference_trial = next(item for item in TRIALS if item.case == trial.case and not item.expect_reject)
    reference = make_report(reference_trial, "transport-reference")
    assert compare_reports(reference, report) == compare_reports(reference, expected)


def test_strict_opt_in_closes_observed_workflow_gaps_without_relabeling(result):
    strict = evaluate("strict-v2")
    assert result["manifest_sha256"] == strict["manifest_sha256"]
    assert strict["qualification_policy"] == "retail-workflow-strict-v2"
    assert strict["confusion_matrix"] == {
        "TP": 16, "FP": 0, "TN": 16, "FN": 0, "sensitivity": 1.0, "specificity": 1.0,
    }
    assert strict["missed"] == strict["false_alarms"] == []
    assert strict["integrity_controls"] == result["integrity_controls"]
    assert [row["evidence_sha256"] for row in strict["trials"]] == [
        row["evidence_sha256"] for row in result["trials"]
    ]
    assert [row["id"] for before, row in zip(result["trials"], strict["trials"])
            if before["observed_reject"] != row["observed_reject"]] == result["missed"]


def test_strict_cli_success_is_opt_in(tmp_path):
    path = tmp_path / "strict.json"
    assert main(["--policy", "strict-v2", "--out", str(path)]) == 0
    assert json.loads(path.read_text())["confusion_matrix"]["FN"] == 0
