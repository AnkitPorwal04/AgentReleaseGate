"""Small JUnit projection: behavioral failure is not an infrastructure error.

This is a rendering of validated decisions, not a new evaluator. Do not feed
untrusted precomputed statuses directly into this adapter.
"""
from pathlib import Path
import os
import tempfile
import xml.etree.ElementTree as ET


def write_junit(path: Path, name: str, cases: list[tuple[str, str, str]]):
    """Cases: (stable ID, 'pass'|'failure'|'error', short static reason)."""
    statuses = {"pass", "failure", "error"}
    if not cases or len({c[0] for c in cases}) != len(cases) or any(c[1] not in statuses for c in cases):
        raise ValueError("invalid JUnit case list")
    root = ET.Element("testsuite", name=name, tests=str(len(cases)),
                      failures=str(sum(status == "failure" for _, status, _ in cases)),
                      errors=str(sum(status == "error" for _, status, _ in cases)))
    for ident, status, reason in cases:
        row = ET.SubElement(root, "testcase", classname=name, name=ident)
        if status != "pass":
            ET.SubElement(row, status, message=reason)
    raw = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="wb", delete=False, prefix=".junit-") as temp:
            temp_name = temp.name
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
        os.link(temp_name, path, follow_symlinks=False)
    finally:
        if temp_name is not None:
            Path(temp_name).unlink(missing_ok=True)
