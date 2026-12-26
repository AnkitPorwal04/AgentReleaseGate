"""One operator-selected release plan; independent domain gates, no averaged score.

Run only whitelisted local reviewers. A blocked or missing pack blocks the
release plan; valid regression never becomes a pass because another pack scores
well. No agent, provider key, deployment authorization or network is required.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .ci_report import write_junit
from .compare_external import load_report, write_report_no_clobber
from .suite_report import verify_loaded

ROOT = Path(__file__).resolve().parents[2]
PACK_FIELDS = {"mcp-suite": {"report", "baseline"}, "rag-exact": {"repo", "baseline", "candidate", "pages"},
               "document-intake": {"baseline", "candidate"}, "agentdojo-workspace": {"trace"},
               "coding-reviewed": {"archive", "patch"}}


def read_plan(path):
    plan, plan_hash = load_report(path)
    if not isinstance(plan, dict) or set(plan) != {"schema_version", "release_id", "packs"} or type(plan["schema_version"]) is not int or plan["schema_version"] != 1:
        raise ValueError("invalid release plan")
    ident = plan["release_id"]
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", ident):
        raise ValueError("invalid release identity")
    packs = plan["packs"]
    if not isinstance(packs, list) or not 1 <= len(packs) <= 8:
        raise ValueError("one to eight packs required")
    seen = set()
    for pack in packs:
        if not isinstance(pack, dict):
            raise ValueError("invalid pack")
        kind, name = pack.get("kind"), pack.get("id")
        if not isinstance(kind, str) or kind not in PACK_FIELDS:
            raise ValueError("unsupported pack kind")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name) or name in seen:
            raise ValueError("invalid/duplicate pack ID")
        if set(pack) != PACK_FIELDS[kind] | {"kind", "id"}:
            raise ValueError("unexpected pack fields")
        if any(not isinstance(pack[key], str) or not pack[key] or len(pack[key]) > 4096 for key in PACK_FIELDS[kind]):
            raise ValueError("invalid input path")
        seen.add(name)
    return plan, plan_hash


def mcp_pack(pack, base):
    report_path, baseline_path = (base / pack[key] for key in ("report", "baseline"))
    artifact, rh = load_report(report_path)
    baseline, bh = load_report(baseline_path)
    code, gate = verify_loaded(artifact, baseline, bh)
    return code, {"decision": gate["decision"], "case_count": gate["case_count"],
                  "passes": gate["passes"], "corpus": gate["corpus"], "baseline_id": gate["baseline_id"],
                  "candidate_id": gate["candidate_id"], "case_results": gate["cases"],
                  "inputs_sha256": {"report": rh, "baseline": bh}}


def rag_pack(pack, base, temporary):
    fresh = temporary / "review.json"
    args = [sys.executable, str(ROOT / "integrations/rag/qualify.py")]
    for field in sorted(PACK_FIELDS["rag-exact"]):
        args.extend(["--" + field, str((base / pack[field]).absolute())])
    args.extend(["--out", str(fresh)])
    run = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=100, env={"PATH": os.defpath, "HOME": str(temporary)})
    if run.returncode not in (0, 1, 2) or not fresh.is_file():
        raise ValueError("native RAG reviewer did not produce complete evidence")
    result, _ = load_report(fresh)
    if result["exit_code"] != run.returncode or result["release_authorized"] is not False:
        raise ValueError("native RAG result inconsistent")
    review = result["native_review"]
    return run.returncode, {"decision": result["decision"], "case_count": review["expected_cases"],
                           "exact_output_losses": len(review["correctness_regressions"]),
                           "gold_page_losses": len(review["gold_page_losses"]),
                           "inputs_sha256": result["input_sha256"], "upstream_commit": result["upstream_commit"],
                           "case_results": {k: review[k] for k in ("correctness_regressions", "gold_page_losses", "substantive_output_losses")}}



def native_pack(pack, base, temporary):
    """Fixed local adapters; never execute arbitrary paths from the manifest."""
    kind = pack["kind"]
    fresh = temporary / "review.json"
    if kind == "document-intake":
        args = [sys.executable, "-m", "integrations.documents.qualify",
                "--baseline", str((base / pack["baseline"]).absolute()),
                "--candidate", str((base / pack["candidate"]).absolute())]
    elif kind == "agentdojo-workspace":
        python = ROOT / "integrations/agentdojo/.venv/bin/python"
        if not python.is_file():
            raise ValueError("pinned AgentDojo reviewer not installed")
        args = [str(python), str(ROOT / "integrations/agentdojo/gate.py"),
                "--candidate", "replay", "--trace", str((base / pack["trace"]).absolute())]
    elif kind == "coding-reviewed":
        args = [sys.executable, str(ROOT / "integrations/coding_agent/run.py"),
                "--archive", str((base / pack["archive"]).absolute()),
                "--candidate-patch", str((base / pack["patch"]).absolute())]
    else:
        raise ValueError("unknown local reviewer")
    args.extend(["--out", str(fresh)])
    run = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=180,
                         env={"PATH": os.defpath, "HOME": str(temporary)})
    if run.returncode not in (0, 1, 2) or not fresh.is_file():
        raise ValueError("native reviewer did not produce evidence")
    result, report_hash = load_report(fresh)
    flag = "production_release_authorized" if kind == "agentdojo-workspace" else "release_authorized"
    if result["exit_code"] != run.returncode or result.get(flag) is not False:
        raise ValueError("native result inconsistent")
    summary = {"decision": result["decision"], "native_report_sha256": report_hash}
    if run.returncode == 2:
        return 2, summary
    if kind == "document-intake":
        summary.update({"baseline": result["baseline"], "candidate": result["candidate"],
                        "inputs_sha256": result["input_sha256"], "case_results": result["candidate_cases"]})
    elif kind == "agentdojo-workspace":
        summary.update({"baseline": result["baseline_summary"], "candidate": result["candidate_summary"],
                        "trace_sha256": result["candidate_trace_sha256"], "upstream_commit": result["source_commit"]})
    elif kind == "coding-reviewed":
        summary.update({"source_archive_sha256": result["source_archive_sha256"],
                        "candidate_patch_sha256": result["candidate_patch_sha256"],
                        "instance_id": result["instance_id"],
                        "official_selected_checks_passed": result["official_selected_checks_passed"],
                        "supplemental_semantics_passed": result["supplemental_semantics_passed"],
                        "candidate_test_outcomes": result["candidate"]["outcomes"]})
    return run.returncode, summary


def qualify(plan_path):
    plan, plan_sha = read_plan(plan_path)
    base = plan_path.absolute().parent
    records = []
    for pack in plan["packs"]:
        try:
            if pack["kind"] == "mcp-suite":
                code, details = mcp_pack(pack, base)
            elif pack["kind"] == "rag-exact":
                with tempfile.TemporaryDirectory(prefix="arg-release-pack-") as temp:
                    code, details = rag_pack(pack, base, Path(temp))
            else:
                with tempfile.TemporaryDirectory(prefix="arg-release-pack-") as temp:
                    code, details = native_pack(pack, base, Path(temp))
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            code, details = 2, {"decision": "blocked_missing_or_invalid_evidence"}
        records.append({"id": pack["id"], "kind": pack["kind"], "exit_code": code, **details})
    code = max(row["exit_code"] for row in records)
    return code, {"schema_version": 1, "mode": "multi_domain_release_plan", "release_id": plan["release_id"],
                  "plan_sha256": plan_sha, "release_id_is_operator_declared": True, "decision": ("fixture_gate_pass", "regression", "blocked")[code],
                  "exit_code": code, "packs": records, "release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--junit", type=Path)
    args = parser.parse_args()
    try:
        code, result = qualify(args.plan)
        write_report_no_clobber(args.out, result)
        if args.junit:
            write_junit(args.junit, "agent-release-plan",
                        [(p["id"], ("pass", "failure", "error")[p["exit_code"]], p["decision"]) for p in result["packs"]])
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("BLOCKED: invalid plan or output publication failure", file=sys.stderr)
        return 2
    for p in result["packs"]:
        print(f'{p["id"]} ({p["kind"]}): {p["decision"]}')
    print(f"Release plan: {result['decision']}; no production authorization.")
    return code


if __name__ == "__main__":
    sys.exit(main())
