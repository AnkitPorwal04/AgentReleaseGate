"""Offline evaluator-evidence tests; actual upstream execution is a separate workflow."""
import importlib.util
import json
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[1] / "integrations/coding_agent"
spec = importlib.util.spec_from_file_location("coding_pack", PACK / "run.py")
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)


def test_manifest_pins_official_patches_and_distinct_oracle():
    m = json.loads((PACK / "manifest.json").read_bytes())
    for name, sha in m["patch_sha256"].items():
        assert pack.digest((PACK / "fixtures" / name).read_bytes()) == sha
    assert len(m["official_fail_to_pass"]) == 1
    assert len(m["official_pass_to_pass_selected"]) == 12 < m["official_pass_to_pass_total"]
    assert len(m["supplemental"]) == 2
    assert set(m["supplemental"]).isdisjoint(m["official_fail_to_pass"] + m["official_pass_to_pass_selected"])


def test_independent_semantic_gate_cannot_be_replaced_by_official_pass():
    m = json.loads((PACK / "manifest.json").read_bytes())
    state = {n:"passed" for n in m["official_pass_to_pass_selected"]}
    base = {"outcomes":{**state, **{n:"failed" for n in m["official_fail_to_pass"] + m["supplemental"]}}}
    gold = {"outcomes":{**base["outcomes"], **{n:"passed" for n in m["official_fail_to_pass"]}}}
    code, decision = pack.evaluate(m, base, gold)
    assert code == 1 and decision["official_selected_checks_passed"] and not decision["supplemental_semantics_passed"]
    full = {"outcomes":{n:"passed" for n in base["outcomes"]}}
    assert pack.evaluate(m, base, full)[0] == 0
    with pytest.raises(pack.Blocked):
        pack.evaluate(m, full, full)  # missing baseline failure invalidates the study


def test_junit_exact_test_ids_and_agreement():
    tests = ["tests/test_requests.py::Class::test_case", "test_release_semantics.py::test_other"]
    good = b'<testsuites><testsuite><testcase classname="tests.test_requests.Class" name="test_case"/><testcase classname="test_release_semantics" name="test_other"><failure/></testcase></testsuite></testsuites>'
    assert pack.parse_junit(good, tests, 1) == dict(zip(tests, ("passed", "failed")))
    with pytest.raises(pack.Blocked):
        pack.parse_junit(good, tests, 0)
    for mutation in (good.replace(b'<failure/>', b'<skipped/>'),
                     good.replace(b'<failure/>', b'<error/>'),
                     good.replace(b'test_case', b'other_case'),
                     good.replace(b' classname="test_release_semantics" name="test_other"', b' classname="tests.test_requests.Class" name="test_case"')):
        with pytest.raises(pack.Blocked):
            pack.parse_junit(mutation, tests, 1)
    with pytest.raises(pack.Blocked):
        pack.parse_junit(b'<testsuite/>', tests, 0)


def test_invalid_source_archive_fails_closed_before_execution(tmp_path):
    source = tmp_path / "source.tar.gz"
    source.write_bytes(b"not the pinned archive")
    output = tmp_path / "result.json"
    assert pack.main(["--archive",str(source),"--profile","local-control","--out",str(output)]) == 2
    result = json.loads(output.read_bytes())
    assert result["decision"] == "blocked_invalid_or_incomplete_evidence" and result["release_authorized"] is False
    assert "baseline" not in result and "candidate" not in result
    original = output.read_bytes()
    assert pack.main(["--archive",str(source),"--profile","upstream-gold","--out",str(output)]) == 2
    assert output.read_bytes() == original


def test_incomplete_evidence_diagnostic_allowlists_phases_and_error_categories():
    private_output = b"synthetic-private-log-value"
    observed = pack.incomplete_evidence_diagnostic(
        "base", 1, private_output,
        b"CODING_GATE_STAGE imports\nCODING_GATE_STAGE outside_read\n"
        b"CODING_GATE_STAGE synthetic-private-log-value\nRuntimeError: sandbox operation unexpectedly allowed\n",
        False,
    )
    assert observed["last_observed_phase"] == "outside_read"
    assert observed["error_category"] == "unexpected_allowed_operation"
    assert observed["process_exit"] == 1 and not observed["junit_present"]
    assert private_output.decode() not in json.dumps(observed)
    early = pack.incomplete_evidence_diagnostic("base", 1, b"", b"sandbox-exec: redacted", False)
    assert early["last_observed_phase"] == "before_child"
    assert early["error_category"] == "sandbox_exec_error"


def test_diagnostic_failure_remains_blocked_and_redacts_logs(tmp_path, monkeypatch):
    source = tmp_path / "source.tar.gz"
    source.write_bytes(b"not executed")
    output = tmp_path / "result.json"
    manifest = json.loads((PACK / "manifest.json").read_bytes())
    monkeypatch.setattr(pack, "verify_inputs", lambda _: (manifest, "manifest-hash", b"not executed"))
    monkeypatch.setattr(pack.sys, "platform", "darwin")
    original_tempdir = pack.tempfile.TemporaryDirectory
    monkeypatch.setattr(pack.tempfile, "TemporaryDirectory", lambda **kw: original_tempdir(dir=tmp_path))
    diagnostic = pack.incomplete_evidence_diagnostic("base", 1, b"", b"CODING_GATE_STAGE pytest_import\nModuleNotFoundError", False)

    def fail(*args):
        raise pack.EvidenceBlocked("missing or oversized test evidence (base, exit 1)", diagnostic)

    monkeypatch.setattr(pack, "run_variant", fail)
    assert pack.main(["--archive", str(source), "--profile", "local-control", "--out", str(output)]) == 2
    result = json.loads(output.read_bytes())
    assert result["diagnostic"] == diagnostic
    assert result["decision"] == "blocked_invalid_or_incomplete_evidence"
    assert result["release_authorized"] is False and "baseline" not in result and "candidate" not in result
