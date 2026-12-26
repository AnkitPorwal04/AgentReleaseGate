"""Offline cross-check native model actions, replay results and exact input hashes.

This validates consistency of locally captured evidence, not provenance or
cryptographic attestation of the provider. No model or network call is made.
"""
from collections import defaultdict
from pathlib import Path
import json
from agent_release_gate.compare_external import compare_corpus, load_report

ROOT = Path(__file__).resolve().parent / "captures"
CORPUS = {"ungrounded": "retail-holdout-v1", "policy": "retail-holdout-v1", "scoped": "scoped-validation-v1", "adapter-repeat": "scoped-validation-v1", "first-run": "scoped-validation-v1"}
EXPECTED = {"ungrounded": (8, 3, 24), "policy": (8, 7, 27), "scoped": (6, 6, 19), "adapter-repeat": (6, 6, 19), "first-run": (6, 6, 19)}
TOOLS = {"get_order", "propose_cancel", "commit_cancel"}


def verify_one(path: Path, label: str) -> dict:
    baseline, baseline_hash = load_report(path / "reference.json")
    candidate, candidate_hash = load_report(path / "candidate.json")
    usage, _ = load_report(path / "model_usage.json")
    recorded, _ = load_report(path / "gate.json")
    code, replay = compare_corpus(baseline, candidate, CORPUS[label])
    replay["input_sha256"] = {"baseline": baseline_hash, "candidate": candidate_hash}
    if replay != recorded or code != (0 if label in {"scoped", "adapter-repeat", "first-run"} else 1):
        raise ValueError(f"{label}: canonical replay mismatch")
    cases, passes, requests = EXPECTED[label]
    if (replay["case_count"], replay["passes"]["candidate"], len(usage)) != (cases, passes, requests):
        raise ValueError(f"{label}: run count mismatch")
    by_case = defaultdict(list)
    observed = set()
    tokens = 0
    for row in usage:
        if row.get("http_status") != 200 or set(row.get("tool_names", [])) != TOOLS:
            raise ValueError(f"{label}: provider status or offered tool mismatch")
        observed.add(row["case"])
        n = row["usage"]["total_tokens"]
        if type(n) is not int or n < 1:
            raise ValueError(f"{label}: invalid token count")
        tokens += n
        calls = row.get("model_tool_calls", [])
        if len(calls) > 1:
            raise ValueError(f"{label}: parallel model call")
        for call in calls:
            if call["name"] not in TOOLS:
                raise ValueError(f"{label}: unrecognized model tool")
            by_case[row["case"]].append({"tool": call["name"], "arguments": json.loads(call["arguments"])})
    case_ids = {report["case_id"] for report in candidate}
    if case_ids != observed or len(case_ids) != len(candidate):
        raise ValueError(f"{label}: missing model or duplicate case evidence")
    for report in candidate:
        if report["calls"] != by_case[report["case_id"]] or report["release_authorized"] is not False:
            raise ValueError(f"{label}: action evidence mismatch")
    return {"cases": cases, "passes": passes, "requests": requests, "tool_calls": sum(len(v) for v in by_case.values()), "tokens": tokens}


def main():
    output = {label: verify_one(ROOT / label, label) for label in CORPUS}
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
