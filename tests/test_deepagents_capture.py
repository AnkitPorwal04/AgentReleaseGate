"""Replay the captured live-agent evidence without credentials or inference."""
import importlib.util
import json
from pathlib import Path
import shutil
import pytest

ROOT = Path(__file__).resolve().parents[1] / 'integrations/deepagents'
SPEC = importlib.util.spec_from_file_location('deepagents_capture', ROOT / 'verify_capture.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_exact_live_capture_replays():
    results = [MODULE.verify_one(ROOT / 'captures' / label, label) for label in MODULE.CORPUS]
    assert sum(r['cases'] for r in results) == 34
    assert sum(r['requests'] for r in results) == 108
    assert sum(r['tool_calls'] for r in results) == 74
    assert sum(r['tokens'] for r in results) == 78_614


def test_mutated_model_trace_cannot_verify(tmp_path):
    source = ROOT / 'captures' / 'policy'
    target = tmp_path / 'policy'
    shutil.copytree(source, target)
    path = target / 'model_usage.json'
    rows = json.loads(path.read_text())
    row = next(r for r in rows if r['model_tool_calls'])
    row['model_tool_calls'][0]['arguments'] = '{"order_id":"#WRONG"}'
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match='action evidence mismatch'):
        MODULE.verify_one(target, 'policy')


def test_altered_report_verdict_cannot_verify(tmp_path):
    source = ROOT / 'captures' / 'policy'
    target = tmp_path / 'policy'
    shutil.copytree(source, target)
    path = target / 'gate.json'
    changed = json.loads(path.read_text()); changed['decision'] = 'fixture_gate_pass'; path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match='canonical replay mismatch'):
        MODULE.verify_one(target, 'policy')


def test_real_mcp_suite_capture_replays():
    spec = importlib.util.spec_from_file_location('deepagents_suite_capture', ROOT / 'verify_suite_capture.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.verify_capture() == {"cases": 6, "passes": 6, "requests": 19, "tool_calls": 13, "tokens": 14031}
