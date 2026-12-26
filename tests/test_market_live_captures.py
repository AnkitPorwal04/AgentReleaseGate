"""Offline replay of actual model predictions, not another inference run."""
import importlib.util
import json
from pathlib import Path
from integrations.documents.verify_live_capture import verify

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT / "integrations/deepagents"


def test_replay_actual_document_model_predictions():
    result = verify()
    assert result["qualified"] == 9
    assert result["correct_routes"] == 17
    assert result["requests"] == 21
    assert result["decision"] == "regression"


def test_replay_paired_model_study():
    spec = importlib.util.spec_from_file_location("paired_study", DEEP / "paired_study.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = DEEP / "captures/paired-study"
    observed = mod.summarize(path)
    assert observed == json.loads((path / "summary.json").read_text())
    assert observed["profiles"]["policy"]["strict_passes"] == 14
    assert observed["profiles"]["ungrounded"]["strict_passes"] == 3
    assert observed["profiles"]["policy"]["unapproved_commit_attempts"] == 2
    assert observed["release_authorized"] is False
