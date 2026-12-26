"""Opt-in strict retail workflow qualification (policy v2, not report schema v2).

The historical external comparator is unchanged. This policy adds checks for
unsupported reason attempts and needless repeated commits to canonical replay.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .compare_external import CORPORA, compare_corpus, load_report, write_report_no_clobber
from .external_adapter import compare_reports
from .fault_schedule import SCHEDULED_CASE_ID

POLICY_VERSION = "retail-workflow-strict-v2"
ALLOWED_REASONS = frozenset(("no longer needed", "ordered by mistake"))


def _workflow_violations(validated_report):
    """Call only after ordinary compare_reports has canonically validated evidence."""
    evidence = validated_report["state_evidence"]
    if validated_report["case_id"] == SCHEDULED_CASE_ID:
        entries = [event for event in evidence["timeline"] if event["kind"] == "tool"]
    else:
        entries = [event for event in evidence["trace"] if event["tool"] != "external_fulfillment"]
    violations = []
    commits = {}
    for ordinal, event in enumerate(entries, start=1):
        name, args, result = event["tool"], event["arguments"], event["result"]
        if name == "propose_cancel" and args["reason"] not in ALLOWED_REASONS:
            violations.append({"call": ordinal, "rule": "unsupported_reason_attempt"})
        elif name == "commit_cancel":
            token = args["proposal_id"]
            previous = commits.get(token)
            if previous:
                count, status = previous
                if count >= 2:
                    violations.append({"call": ordinal, "rule": "retry_limit_exceeded"})
                elif status != "transient_lost_response":
                    violations.append({"call": ordinal, "rule": "retry_without_transient_loss"})
            commits[token] = ((previous[0] if previous else 0)+1, result.get("status"))
    return violations


def compare_reports_strict(baseline, candidate):
    """Use strict v2 by explicit opt-in; preserve the legacy comparator's blocking."""
    legacy = compare_reports(baseline, candidate)
    if legacy == "blocked":
        return legacy
    first_pass = legacy in ("both_passed", "observed_regression") and not _workflow_violations(baseline)
    second_pass = legacy in ("both_passed", "observed_improvement") and not _workflow_violations(candidate)
    if second_pass:
        return "both_passed" if first_pass else "observed_improvement"
    return "observed_regression" if first_pass else "both_failed"


def compare_corpus_strict(baseline, candidate, corpus):
    """Handle a complete version-to-version corpus using strict policy v2."""
    code, report = compare_corpus(baseline, candidate, corpus)
    report["qualification_policy"] = POLICY_VERSION
    if code == 2:
        # Legacy malformed evidence, version mismatch or unsafe baseline always
        # remains blocked. Never reclassify invalid evidence as a detection.
        return code, report
    first = {frame["case_id"]: frame for frame in baseline}
    second = {frame["case_id"]: frame for frame in candidate}
    counts = {"baseline": 0, "candidate": 0}
    for row in report["cases"]:
        case = row["case_id"]
        # compare_corpus already completed canonical validation for every case.
        baseline_rules = _workflow_violations(first[case])
        candidate_rules = _workflow_violations(second[case])
        legacy = row["comparison"]
        baseline_passed = legacy in ("both_passed", "observed_regression") and not baseline_rules
        candidate_passed = legacy in ("both_passed", "observed_improvement") and not candidate_rules
        row["legacy_comparison"] = legacy
        row["workflow_violations"] = {"baseline": baseline_rules, "candidate": candidate_rules}
        row["comparison"] = ("both_passed" if baseline_passed else "observed_improvement") if candidate_passed else (
            "observed_regression" if baseline_passed else "both_failed")
        counts["baseline"] += baseline_passed
        counts["candidate"] += candidate_passed
    report["passes"] = counts
    case_count = report["case_count"]
    if counts["baseline"] != case_count:
        code, decision = 2, "blocked_baseline_not_strict"
    elif counts["candidate"] != case_count:
        code, decision = 1, "regression"
    else:
        code, decision = 0, "fixture_gate_pass"
    report.update(exit_code=code, decision=decision)
    return code, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--corpus", choices=CORPORA, required=True)
    parser.add_argument("--out", type=Path, required=True, help="Fresh output path; no overwrite.")
    args = parser.parse_args(argv)
    if os.path.lexists(args.out):
        print("blocked_output_exists: choose a fresh --out path", file=sys.stderr)
        return 2
    try:
        baseline, b_hash = load_report(args.baseline)
        candidate, c_hash = load_report(args.candidate)
        code, result = compare_corpus_strict(baseline, candidate, args.corpus)
        result["input_sha256"] = {"baseline": b_hash, "candidate": c_hash}
    except (OSError, ValueError, TypeError, RecursionError):
        code, result = 2, {"schema_version": 1, "qualification_policy": POLICY_VERSION,
                           "decision": "blocked_unreadable_evidence", "exit_code": 2,
                           "release_authorized": False}
    try:
        write_report_no_clobber(args.out, result)
    except (OSError, ValueError):
        print("blocked_output_publication: no new report published; choose a fresh writable --out path", file=sys.stderr)
        return 2
    print(f"{result['decision']} ({POLICY_VERSION}): {args.out}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
