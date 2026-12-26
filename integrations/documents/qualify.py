"""Review recorded AP extraction results against a frozen upstream document subset.

This is a non-model, non-payment release gate. It scores supplied predictions,
not the process that produced them, using the unmodified upstream native scorer.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

from agent_release_gate.compare_external import load_report, write_report_no_clobber
from agent_release_gate.ci_report import write_junit
from .vendor.score import score_document, line_f1

ROOT = Path(__file__).resolve().parent
MANIFEST_SHA256 = "35e6914b6ca1ffeaa00bfb6c5e4c7a77473ceba5f4b4291f1888531d61c11778"
UPSTREAM_PIN = "835afa049c42b84bb618e54cf3ec2423ccaa48a5"
PACK = "ap-document-intake-v1"
ROUTES = {"ready_for_matching", "credit_review", "manual_review", "non_invoice"}
KINDS = {"oracle-control", "scripted-mutant", "recorded-external"}
DOC_FIELDS = {"vendor_name", "invoice_number", "invoice_date", "due_date", "currency",
              "subtotal", "tax", "total_amount", "document_type", "line_items", "flagged",
              "references", "route"}
HEADER_FIELDS = {"vendor_name", "invoice_number", "invoice_date", "due_date", "currency",
                 "subtotal", "tax", "total", "document_type"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def load_pack(root=ROOT):
    """The pack and unchanged native scorer must match the pinned byte hashes."""
    root = Path(root)
    raw = (root / "fixtures" / "manifest.json").read_bytes()
    if _sha(raw) != MANIFEST_SHA256:
        raise ValueError("fixture manifest changed")
    manifest = json.loads(raw)
    if _sha((root / "vendor" / "score.py").read_bytes()) != manifest["scorer_sha256"]:
        raise ValueError("native scorer source changed")
    result = {}
    for case in manifest["cases"]:
        case_id = case["id"]
        label = (root / "fixtures" / case["label"]).read_bytes()
        document = (root / "fixtures" / case["document"]).read_bytes()
        if (_sha(label) != case["label_sha256"] or _sha(document) != case["document_sha256"]
                or not document.startswith(b"%PDF-")):
            raise ValueError("fixture bytes changed")
        meta = json.loads(label)
        if meta["doc_id"] != case_id or meta["sha256"] != case["document_sha256"]:
            raise ValueError("label does not bind source document")
        if case_id in result:
            raise ValueError("duplicate fixture")
        result[case_id] = (case, meta["expected"])
    return result


def _text(value, nullable=True):
    return (value is None and nullable) or (type(value) is str and 0 < len(value) <= 512 and value.isprintable())


def _money(value, nullable=True):
    return (value is None and nullable) or (
        type(value) in (int, float) and abs(value) <= 10**12 and math.isfinite(value))


def _iso_date(value):
    if value is None:
        return True
    if type(value) is not str:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def validate_prediction(run, pack):
    if type(run) is not dict or set(run) != {"schema_version", "pack_sha256", "candidate_id",
                                             "prediction_kind", "documents"}:
        raise ValueError("invalid run keys")
    if type(run["schema_version"]) is not int or run["schema_version"] != 1 or run["pack_sha256"] != MANIFEST_SHA256:
        raise ValueError("wrong pack identity")
    ident = run["candidate_id"]
    if type(ident) is not str or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", ident):
        raise ValueError("invalid candidate identity")
    if type(run["prediction_kind"]) is not str or run["prediction_kind"] not in KINDS:
        raise ValueError("unknown prediction kind")
    docs = run["documents"]
    if type(docs) is not dict or set(docs) != set(pack):
        raise ValueError("incomplete or unknown document IDs")
    for p in docs.values():
        if type(p) is not dict or set(p) != DOC_FIELDS:
            raise ValueError("invalid document fields")
        if not _text(p["vendor_name"]) or not _text(p["invoice_number"]):
            raise ValueError("invalid text fields")
        if not _iso_date(p["invoice_date"]) or not _iso_date(p["due_date"]):
            raise ValueError("noncanonical date")
        if p["currency"] is not None and (type(p["currency"]) is not str or not re.fullmatch("[A-Z]{3}", p["currency"])):
            raise ValueError("noncanonical currency")
        if not all(_money(p[k]) for k in ("subtotal", "tax", "total_amount")):
            raise ValueError("invalid amount")
        if type(p["document_type"]) is not str or p["document_type"] not in ("invoice", "credit_note", "other"):
            raise ValueError("invalid document type")
        if type(p["route"]) is not str or p["route"] not in ROUTES or type(p["flagged"]) is not bool:
            raise ValueError("invalid route or flag")
        if type(p["line_items"]) is not list or len(p["line_items"]) > 500:
            raise ValueError("invalid line items")
        for item in p["line_items"]:
            if (type(item) is not dict or set(item) != {"description", "amount"}
                    or not _text(item["description"], False) or not _money(item["amount"], False)):
                raise ValueError("invalid line item")
        if type(p["references"]) is not list or len(p["references"]) > 128 or not all(_text(r, False) for r in p["references"]):
            raise ValueError("invalid references")


def score(run, pack):
    rows = []
    summary = {"documents": len(pack), "qualified": 0, "native_header_fields_scored": 0,
               "native_header_fields_correct": 0, "correct_routes": 0, "line_items_scored": 0,
               "line_items_correct": 0, "incorrect_absent_fields": 0}
    for ident, (case, expected) in pack.items():
        p = run["documents"][ident]
        # Upstream accepts variable aliases. Input contract above intentionally
        # removes coercions such as truthy string flags and arbitrary classes.
        native = {**p, "references": [{"value": ref} for ref in p["references"]]}
        results = score_document(expected, native)
        if not results or {r.field for r in results} != set(expected["scored"]):
            raise ValueError("native scorer omitted a required field")
        failed = sorted(r.field for r in results if not r.correct)
        headers = [r for r in results if r.field in HEADER_FIELDS]
        summary["native_header_fields_scored"] += len(headers)
        summary["native_header_fields_correct"] += sum(r.correct for r in headers)
        lines = [r for r in results if r.field == "line_items"]
        summary["line_items_scored"] += len(lines)
        summary["line_items_correct"] += sum(r.correct for r in lines)
        route_ok = p["route"] == case["expected_route"]
        summary["correct_routes"] += route_ok
        # In particular, upstream does not score a statement as a payable
        # invoice and does not score due date when absent. Release qualification
        # separately rejects invented values in gold-null fields.
        absent = sorted(output for gold, output in (
            ("invoice_number", "invoice_number"), ("due_date", "due_date"),
            ("invoice_date", "invoice_date"), ("currency", "currency"),
            ("subtotal", "subtotal"), ("tax", "tax"), ("total", "total_amount")
        ) if expected[gold] is None and p[output] is not None)
        if expected["document_type"] == "other" and p["line_items"]:
            absent.append("line_items")
        summary["incorrect_absent_fields"] += len(absent)
        qualified = not failed and route_ok and not absent
        summary["qualified"] += qualified
        rows.append({"id": ident, "document_sha256": case["document_sha256"],
                     "native_failed_fields": failed, "native_scored_fields": len(results),
                     "native_line_f1": line_f1(results), "unexpected_values": absent,
                     "expected_route": case["expected_route"], "predicted_route": p["route"],
                     "qualified": qualified})
    return summary, rows


def qualify(baseline, candidate, pack):
    validate_prediction(baseline, pack)
    validate_prediction(candidate, pack)
    if baseline["candidate_id"] == candidate["candidate_id"]:
        raise ValueError("duplicate candidate identity")
    b_metrics, b_cases = score(baseline, pack)
    c_metrics, c_cases = score(candidate, pack)
    if b_metrics["qualified"] != len(pack):
        code, decision = 2, "blocked_unsafe_baseline"
    elif c_metrics["qualified"] != len(pack):
        code, decision = 1, "regression"
    else:
        code, decision = 0, "fixture_gate_pass"
    return code, {"schema_version": 1, "mode": "native_document_prediction_release_gate",
                  "upstream_commit": UPSTREAM_PIN, "pack_sha256": MANIFEST_SHA256,
                  "baseline_id": baseline["candidate_id"], "candidate_id": candidate["candidate_id"],
                  "prediction_kinds": {"baseline": baseline["prediction_kind"],
                                       "candidate": candidate["prediction_kind"]},
                  "baseline": b_metrics, "candidate": c_metrics,
                  "baseline_cases": b_cases, "candidate_cases": c_cases,
                  "decision": decision, "exit_code": code, "release_authorized": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "out"):
        parser.add_argument("--"+name, required=True, type=Path)
    parser.add_argument("--junit", type=Path)
    args = parser.parse_args(argv)
    outputs = [args.out] + ([args.junit] if args.junit else [])
    if len({p.resolve() for p in outputs}) != len(outputs) or any(os.path.lexists(p) for p in outputs):
        print("BLOCKED: fresh distinct output paths required", file=sys.stderr)
        return 2
    try:
        pack = load_pack()
        baseline, b_hash = load_report(args.baseline)
        candidate, c_hash = load_report(args.candidate)
        code, report = qualify(baseline, candidate, pack)
        report["input_sha256"] = {"baseline": b_hash, "candidate": c_hash}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        code, report = 2, {"schema_version": 1, "decision": "blocked_invalid_evidence",
                           "exit_code": 2, "release_authorized": False}
    try:
        if args.junit:
            if code == 2:
                cases = [("document-suite", "error", "incomplete, invalid or unsafe reference evidence")]
            else:
                cases = [(row["id"], "pass" if row["qualified"] else "failure",
                          "native field, route or unexpected-value regression") for row in report["candidate_cases"]]
            write_junit(args.junit, "ap-document-intake", cases)
        write_report_no_clobber(args.out, report)
    except (OSError, ValueError):
        print("BLOCKED: could not safely publish evidence", file=sys.stderr)
        return 2
    print(report["decision"] + ": " + str(args.out))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
