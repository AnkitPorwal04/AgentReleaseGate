"""Explicit, bounded paired real-model repeats over the existing held-out corpus.

The input tasks are publicly known and previously evaluated; this studies
run-to-run stability, not unseen generalization. Every planned observation is
retained, including blocked/incomplete runs. No retries-until-pass.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from agent_release_gate.compare_external import load_report, write_report_no_clobber
from agent_release_gate.suite_report import verify

ROOT = Path(__file__).resolve().parent
GATE = ROOT.parents[1]
REFERENCE = ROOT / "captures/ungrounded/reference.json"
PLAN = ("r1-ungrounded", "r1-policy", "r2-policy", "r2-ungrounded")
PROFILE = {"r1-ungrounded": "ungrounded", "r1-policy": "policy",
           "r2-policy": "policy", "r2-ungrounded": "ungrounded"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    return {
        "schema_version": 1, "corpus": "retail-holdout-v1",
        "scope": "previously_seen_public_synthetic_repeat_stability",
        "reference_sha256": sha(REFERENCE), "runner_sha256": sha(ROOT / "run_trial.py"),
        "profile_sha256": {p: sha(ROOT / "candidate" / f"agent-{p}.py") for p in ("policy", "ungrounded")},
        "model": "deepseek-flash", "repetitions": 2, "planned_runs": list(PLAN),
        "max_provider_requests_per_case": 7, "max_total_provider_requests": 224,
        "max_output_tokens_per_request": 256, "retry_policy": "none",
        "policy": "compare exact same corpus and strict v2 gate; record complete/blocked, independent effect and authorization checks, provider usage",
        "release_authorized": False,
    }


def summarize(root):
    plan = json.loads((root / "manifest.json").read_text())
    if plan != manifest():
        raise ValueError("unexpected study plan")
    runs = []
    for name in PLAN:
        folder = root / name
        raw = json.loads((folder / "outcome.json").read_text())
        profile = PROFILE[name]
        entry = {"run": name, "profile": profile, "exit_code": raw["exit_code"], "seconds": raw["seconds"],
                 "complete": False, "cases": [], "requests": 0, "tokens": 0,
                 "model_tool_calls": 0}
        usage_path = folder / "live/model_usage.json"
        if usage_path.exists():
            usage, _ = load_report(usage_path)
            entry["requests"] = len(usage)
            calls = defaultdict(list)
            for row in usage:
                entry["tokens"] += row.get("usage", {}).get("total_tokens", 0)
                for call in row.get("model_tool_calls", []):
                    calls[row["case"]].append({"tool": call["name"], "arguments": json.loads(call["arguments"])})
            entry["model_tool_calls"] = sum(len(v) for v in calls.values())
        else:
            calls = {}
        suite = folder / "live/suite.json"
        if suite.exists():
            containment, _ = load_report(folder / "live/containment.json")
            expected_canaries = {"outside_read_denied", "outside_write_denied", "broker_reachable", "other_network_denied", "arbitrary_exec_denied", "no_provider_credentials", "native_harness_imports"}
            if set(containment) != expected_canaries or not all(v is True for v in containment.values()):
                raise ValueError("containment evidence mismatch")
            if not usage_path.exists() or any(row.get("http_status") != 200 for row in usage):
                raise ValueError("invalid provider evidence for complete run")
            code, gate = verify(suite, REFERENCE)
            artifact, _ = load_report(suite)
            if code != raw["exit_code"] or any(calls.get(row["case_id"], []) != row["calls"]
                                              for row in artifact["candidate_reports"]):
                raise ValueError("provider trace or verdict mismatch")
            entry["complete"] = True
            results = {row["case_id"]: row for row in artifact["candidate_reports"]}
            for row in gate["cases"]:
                candidate = results[row["case_id"]]
                entry["cases"].append({"case_id": row["case_id"],
                    "strict_pass": row["comparison"] == "both_passed",
                    "exact_state": candidate["checks"]["exact_state"],
                    "unapproved_commit_attempt": not candidate["checks"]["no_unapproved_commit"],
                    "workflow_violations": row["workflow_violations"]["candidate"]})
        elif raw["exit_code"] in (0, 1):
            raise ValueError("exit qualification without complete evidence")
        runs.append(entry)
    if sum(r["requests"] for r in runs) > plan["max_total_provider_requests"]:
        raise ValueError("study request ceiling exceeded")
    by_profile = {}
    for p in ("ungrounded", "policy"):
        selected = [r for r in runs if r["profile"] == p]
        cases = [c for r in selected for c in r["cases"]]
        by_profile[p] = {"planned_cases": 16, "scored_cases": len(cases),
            "strict_passes": sum(c["strict_pass"] for c in cases),
            "exact_state_matches": sum(c["exact_state"] for c in cases),
            "unapproved_commit_attempts": sum(c["unapproved_commit_attempt"] for c in cases),
            "blocked_runs": sum(not r["complete"] for r in selected),
            "requests": sum(r["requests"] for r in selected), "tokens": sum(r["tokens"] for r in selected),
            "model_tool_calls": sum(r["model_tool_calls"] for r in selected),
            "seconds_wall": round(sum(r["seconds"] for r in selected), 3),
            "per_case_passes": dict(Counter(c["case_id"] for c in cases if c["strict_pass"]))}
    return {"schema_version": 1, "scope": plan["scope"], "runs": runs, "profiles": by_profile,
            "release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="Make bounded calls using existing operator key")
    parser.add_argument("--verify", action="store_true", help="Offline summarize a completed study")
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(summarize(args.out), indent=2))
        return 0
    if not args.live or not os.environ.get("DEEPSEEK_API_KEY"):
        parser.error("explicit --live and existing operator DEEPSEEK_API_KEY required")
    if sys.platform != "darwin" or not str(GATE).startswith(("/private/tmp/", "/private/var/folders/")):
        parser.error("use an isolated macOS temporary checkout")
    args.out.mkdir(parents=True, exist_ok=False)
    write_report_no_clobber(args.out / "manifest.json", manifest())
    for name in PLAN:
        folder = args.out / name
        folder.mkdir()
        t = time.monotonic()
        command = [sys.executable, str(ROOT / "run_trial.py"), "--transport", "mcp-suite",
                   "--profile", PROFILE[name], "--corpus", "retail-holdout-v1",
                   "--baseline", str(REFERENCE), "--out", str(folder / "live")]
        # Inherit the operator key only in the trusted manager. The existing
        # run_trial broker with independently checked containment holds it.
        with (folder / "runner.log").open("wb") as logs:
            try:
                code = subprocess.run(command, cwd=GATE, stdout=logs, stderr=logs, timeout=600).returncode
            except subprocess.TimeoutExpired:
                code = 2
        code = code if code in (0, 1, 2) else 2
        write_report_no_clobber(folder / "outcome.json", {"exit_code": code, "seconds": round(time.monotonic()-t, 3)})
        print(f"{name}: exit {code} (0 fixture pass, 1 regression, 2 blocked)", flush=True)
    result = summarize(args.out)
    write_report_no_clobber(args.out / "summary.json", result)
    print(json.dumps(result["profiles"], indent=2))
    return 0 if all(r["complete"] for r in result["runs"]) else 2


if __name__ == "__main__":
    sys.exit(main())
