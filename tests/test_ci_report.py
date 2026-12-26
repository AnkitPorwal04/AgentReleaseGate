from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
from agent_release_gate.ci_report import write_junit


def test_junit_distinguishes_behavioral_regression_and_infra_error(tmp_path):
    p = tmp_path / "report.xml"
    write_junit(p, "fixture", [("case-a", "pass", ""), ("case-b", "failure", "verified regression"),
                                ("case-c", "error", "incomplete evidence")])
    root = ET.parse(p).getroot()
    assert root.attrib == {"name": "fixture", "tests": "3", "failures": "1", "errors": "1"}
    assert root.find("./testcase[@name='case-b']/failure") is not None
    assert root.find("./testcase[@name='case-c']/error") is not None
    original = p.read_bytes()
    with pytest.raises(FileExistsError):
        write_junit(p, "fixture", [("case", "pass", "")])
    assert p.read_bytes() == original


def test_junit_rejects_duplicate_case_identity(tmp_path):
    p = tmp_path / "new.xml"
    with pytest.raises(ValueError):
        write_junit(p, "fixture", [("duplicate", "pass", ""), ("duplicate", "error", "")])
    assert not p.exists()
