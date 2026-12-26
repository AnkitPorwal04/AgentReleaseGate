"""Recompute the qualification of a completed MCP suite artifact without inference."""
import argparse
from pathlib import Path
import sys
from .ci_report import write_junit
from .compare_external import load_report
from .workflow_policy import compare_corpus_strict
from .suite_mcp import SUPPORTED


def verify(report_path, baseline_path):
    artifact, _ = load_report(report_path)
    baseline, baseline_hash = load_report(baseline_path)
    return verify_loaded(artifact, baseline, baseline_hash)


def verify_loaded(artifact, baseline, baseline_hash):
    if (not isinstance(artifact, dict) or set(artifact) != {
        "schema_version", "mode", "baseline_sha256", "candidate_reports", "gate", "release_authorized"
    } or artifact["schema_version"] != 1 or artifact["mode"] != "sequential_mcp_suite"
            or artifact["baseline_sha256"] != baseline_hash or artifact["release_authorized"] is not False):
        raise ValueError("invalid or mismatched suite artifact")
    gate = artifact["gate"]
    if not isinstance(gate, dict) or gate.get("corpus") not in SUPPORTED:
        raise ValueError("invalid suite gate")
    code, replay = compare_corpus_strict(baseline, artifact["candidate_reports"], gate["corpus"])
    if code not in (0, 1) or gate != replay:
        raise ValueError("canonical suite replay mismatch")
    return code, replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--junit", type=Path, help="Fresh CI JUnit artifact")
    args = parser.parse_args()
    try:
        code, gate = verify(args.report, args.baseline)
    except (OSError, ValueError, TypeError, RecursionError):
        print("BLOCKED: missing, invalid or mismatched suite evidence.", file=sys.stderr)
        if args.junit:
            try:
                write_junit(args.junit, "agent-release-suite", [("suite", "error", "missing or invalid evidence")])
            except OSError:
                pass
        return 2
    if args.junit:
        try:
            write_junit(args.junit, "agent-release-suite", [(row["case_id"], "pass" if row["comparison"] == "both_passed" else "failure", "regression from independently replayed evidence") for row in gate["cases"]])
        except (OSError, ValueError):
            print("BLOCKED: could not publish fresh JUnit evidence.", file=sys.stderr)
            return 2
    print(f"Decision: {gate['decision']} — {gate['passes']['candidate']}/{gate['case_count']} cases")
    for row in gate["cases"]:
        print(f"  {row['case_id']}: {row['comparison']}")
    print("Synthetic fixture qualification only. No production authorization.")
    return code


if __name__ == "__main__":
    sys.exit(main())
