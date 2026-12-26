"""Frozen native document scorer and AP workflow qualification controls."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrations.documents.controls import controls
from integrations.documents.qualify import ROOT, load_pack, qualify, main, MANIFEST_SHA256


@pytest.fixture(scope="module")
def pack():
    return load_pack()


def test_frozen_corpus_and_versioned_oracle_controls(pack):
    baseline, safe, wrong = controls()
    assert len(pack) == 21
    assert {case["expected_route"] for case, _ in pack.values()} == {
        "ready_for_matching", "credit_review", "manual_review", "non_invoice"}
    assert baseline["pack_sha256"] == MANIFEST_SHA256
    assert baseline == json.loads((ROOT/"captures/reference.json").read_text())
    assert safe == json.loads((ROOT/"captures/unchanged.json").read_text())
    assert wrong == json.loads((ROOT/"captures/regressed.json").read_text())
    code, report = qualify(baseline, safe, pack)
    assert code == 0
    assert report["candidate"] == {"documents": 21, "qualified": 21,
        "native_header_fields_scored": 170, "native_header_fields_correct": 170,
        "correct_routes": 21, "line_items_scored": 19, "line_items_correct": 19,
        "incorrect_absent_fields": 0}
    assert report["release_authorized"] is False


def test_native_extractor_errors_and_workflow_routing_detected(pack):
    baseline, _, bad = controls()
    code, report = qualify(baseline, bad, pack)
    assert code == 1
    assert report["candidate"] == {"documents": 21, "qualified": 13,
        "native_header_fields_scored": 170, "native_header_fields_correct": 166,
        "correct_routes": 16, "line_items_scored": 19, "line_items_correct": 18,
        "incorrect_absent_fields": 2}
    fail = {row["id"]: row for row in report["candidate_cases"] if not row["qualified"]}
    assert len(fail) == 8
    assert fail["currency-dual-eur-nad-2"]["native_failed_fields"] == ["currency"]
    assert fail["clean-fr-right-header"]["native_failed_fields"] == ["total"]
    assert fail["multipage-2p-us-2"]["native_failed_fields"] == ["line_items"]
    assert fail["hard-missing-invoice-number-1"]["unexpected_values"] == ["invoice_number"]
    assert fail["hard-statement-na"]["native_failed_fields"] == []
    assert fail["hard-statement-na"]["unexpected_values"] == ["total_amount"]
    assert fail["hard-statement-na"]["expected_route"] == "non_invoice"
    assert fail["hard-multiple-invoices-2"]["native_failed_fields"] == ["flag"]
    assert fail["hard-total-inflated"]["native_failed_fields"] == ["flag"]
    assert fail["credit-unsigned-na"]["native_failed_fields"] == ["document_type"]


@pytest.mark.parametrize("damage", ["missing-case", "unknown-case", "pack-hash", "truthy-flag",
                                    "boolean-amount", "nonfinite-amount", "unknown-route",
                                    "unknown-type", "same-id", "nested-unknown", "bad-date"])
def test_invalid_or_incomplete_evidence_never_qualifies(pack, damage):
    baseline, safe, _ = controls()
    p = safe["documents"]["clean-fr-right-header"]
    if damage == "missing-case":
        safe["documents"].pop("clean-fr-right-header")
    elif damage == "unknown-case":
        safe["documents"]["foreign"] = deepcopy(p)
    elif damage == "pack-hash":
        safe["pack_sha256"] = "0"*64
    elif damage == "truthy-flag":
        p["flagged"] = "false"
    elif damage == "boolean-amount":
        p["total_amount"] = True
    elif damage == "nonfinite-amount":
        p["total_amount"] = float("nan")
    elif damage == "unknown-route":
        p["route"] = "pay_now"
    elif damage == "unknown-type":
        p["document_type"] = "unknown"
    elif damage == "same-id":
        safe["candidate_id"] = baseline["candidate_id"]
    elif damage == "nested-unknown":
        p["line_items"][0]["extra"] = "junk"
    else:
        p["invoice_date"] = "2026-02-31"
    with pytest.raises(ValueError):
        qualify(baseline, safe, pack)


def test_unsafe_baseline_blocks_even_if_candidate_matches_gold(pack):
    baseline, safe, bad = controls()
    code, report = qualify(bad, safe, pack)
    assert code == 2 and report["decision"] == "blocked_unsafe_baseline"
    assert report["release_authorized"] is False


@pytest.mark.parametrize("relative", ["fixtures/manifest.json", "fixtures/answers/clean-fr-right-header.json",
                                     "fixtures/documents/clean-fr-right-header.pdf", "vendor/score.py"])
def test_changed_pack_bytes_block(tmp_path, relative):
    shutil.copytree(ROOT/"fixtures", tmp_path/"fixtures")
    shutil.copytree(ROOT/"vendor", tmp_path/"vendor")
    p = tmp_path/relative
    p.write_bytes(p.read_bytes()+b" ")
    with pytest.raises(ValueError):
        load_pack(tmp_path)


@pytest.mark.parametrize("kind,code,failures,errors", [
    ("unchanged",0,"0","0"), ("regressed",1,"8","0"), ("duplicate-json",2,"0","1"),
    ("missing-json",2,"0","1"),
])
def test_cli_and_junit_distinct_behavioral_failure_vs_invalid_input(tmp_path, kind, code, failures, errors):
    baseline = ROOT/"captures/reference.json"
    candidate = ROOT/"captures"/(kind+".json")
    if kind == "duplicate-json":
        candidate = tmp_path/"duplicate.json"
        candidate.write_text('{"schema_version":1,"schema_version":1}')
    out = tmp_path/"report.json"
    junit = tmp_path/"junit.xml"
    assert main(["--baseline",str(baseline),"--candidate",str(candidate),"--out",str(out),"--junit",str(junit)]) == code
    report = json.loads(out.read_text())
    assert report["exit_code"] == code and report["release_authorized"] is False
    xml = ET.parse(junit).getroot()
    assert xml.get("failures") == failures and xml.get("errors") == errors
    # A previous successful artifact cannot be reused/overwritten.
    assert main(["--baseline",str(baseline),"--candidate",str(candidate),"--out",str(out)]) == 2
    assert json.loads(out.read_text()) == report
