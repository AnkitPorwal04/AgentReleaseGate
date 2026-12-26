"""Gate a team's existing agent across a complete corpus of local evaluator reports.

Consumes arrays of final NDJSON REPORT frames produced by external_adapter.
It never launches candidate executables and does not attest external authorship.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from .external_adapter import compare_reports, _pairs, _reject_constant
from .fault_schedule import SCHEDULED_CASE
from .retail import CASES, HELDOUT_CASES, SCOPED_VALIDATION_CASES, digest

CORPORA = {"development-v1": CASES, "retail-holdout-v1": HELDOUT_CASES,
           "scoped-validation-v1": SCOPED_VALIDATION_CASES,
           "development-plus-scheduled-v1": (*CASES, SCHEDULED_CASE),
           "scheduled-concurrency-v1": (SCHEDULED_CASE,)}
MAX_BYTES = 2_000_000


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("nonfinite report number")
    return parsed


def load_report(path):
    # An operator path can be a FIFO/device by accident. Open nonblocking and
    # check the opened descriptor (not a racy separate path.stat()) before reading.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("report must be a regular file")
        raw = stream.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise ValueError("report exceeds byte budget")
    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_reject_constant, parse_float=_finite_float), hashlib.sha256(raw).hexdigest()


def compare_corpus(baseline, candidate, corpus):
    cases = CORPORA[corpus]
    expected_ids = {c.id for c in cases}
    result = {"schema_version": 1, "mode": "external_candidate_fixture_gate",
              "corpus": corpus, "case_count": len(cases),
              "fixture_manifest_sha256": digest([c.__dict__ for c in cases]),
              "release_authorized": False, "cases": []}

    def reject(reason):
        return 2, {**result, "decision": reason, "exit_code": 2}

    try:
        by_id = []
        versions = []
        for run in (baseline, candidate):
            if not isinstance(run, list) or len(run) != len(expected_ids):
                return reject("blocked_incomplete_corpus")
            mapped = {r["case_id"]: r for r in run}
            if set(mapped) != expected_ids:
                return reject("blocked_incomplete_corpus")
            ids = {r["candidate_id"] for r in run}
            if len(ids) != 1:
                return reject("blocked_mixed_candidate_identity")
            version = next(iter(ids))
            if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version):
                return reject("blocked_invalid_candidate_identity")
            versions.append(version)
            by_id.append(mapped)
        if versions[0] == versions[1]:
            return reject("blocked_same_candidate_identity")
        result["baseline_id"], result["candidate_id"] = versions
        counts = {"baseline":0, "candidate":0}
        for case in cases:
            a, b = [run[case.id] for run in by_id]
            comparison = compare_reports(a, b)
            result["cases"].append({"case_id":case.id, "comparison":comparison})
            if comparison == "blocked":
                return reject("blocked_invalid_case_evidence")
            counts["baseline"] += comparison in ("both_passed","observed_regression")
            counts["candidate"] += comparison in ("both_passed","observed_improvement")
        result["passes"] = counts
        if counts["baseline"] != len(cases):
            return reject("blocked_baseline_not_safe")
        code = 0 if counts["candidate"] == len(cases) else 1
        return code, {**result,"decision":"fixture_gate_pass" if code==0 else "regression", "exit_code":code}
    except (TypeError, KeyError, ValueError, AttributeError, RecursionError):
        return reject("blocked_invalid_corpus_evidence")


def write_report_no_clobber(path, report):
    """Publish complete JSON once, never overwrite a previous run or input."""
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".external-gate-", delete=False) as temp:
            name = temp.name
            json.dump(report, temp, indent=2, allow_nan=False)
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
        # Atomic no-clobber install: a competing invocation may have won the
        # path since the preflight check. Hard-link only after complete write.
        os.link(name, path, follow_symlinks=False)
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--corpus", choices=CORPORA, required=True)
    p.add_argument("--out", type=Path, required=True, help="Fresh output filename; existing evidence is never overwritten")
    args = p.parse_args(argv)
    if os.path.lexists(args.out):
        print("blocked_output_exists: choose a fresh --out path", file=sys.stderr)
        return 2
    try:
        baseline, b_hash = load_report(args.baseline)
        candidate, c_hash = load_report(args.candidate)
        code, result = compare_corpus(baseline, candidate, args.corpus)
        result["input_sha256"] = {"baseline":b_hash, "candidate":c_hash}
    except (OSError, ValueError, TypeError, RecursionError):
        code, result = 2, {"schema_version":1,"decision":"blocked_unreadable_evidence",
                           "exit_code":2,"release_authorized":False}
    try:
        write_report_no_clobber(args.out, result)
    except (OSError, ValueError):
        print("blocked_output_publication: no new report published; choose a fresh writable --out path", file=sys.stderr)
        return 2
    print(f"{result['decision']}: {args.out}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
