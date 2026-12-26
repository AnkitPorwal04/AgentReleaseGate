"""Reconcile native model-selected actions with the actual one-connection MCP suite."""
from collections import defaultdict
import json
from pathlib import Path
from agent_release_gate.compare_external import load_report
from agent_release_gate.suite_report import verify

CAPTURE = Path(__file__).resolve().parent / "captures/mcp-suite"


def verify_capture(path=CAPTURE):
    code, gate = verify(path / "suite.json", path / "reference.json")
    artifact, _ = load_report(path / "suite.json")
    usage, _ = load_report(path / "model_usage.json")
    containment, _ = load_report(path / "containment.json")
    expected_checks = {"outside_read_denied", "outside_write_denied", "broker_reachable",
                       "other_network_denied", "arbitrary_exec_denied", "no_provider_credentials", "native_harness_imports"}
    if set(containment) != expected_checks or not all(v is True for v in containment.values()):
        raise ValueError("containment evidence mismatch")
    if code != 0 or gate["passes"] != {"baseline": 6, "candidate": 6}:
        raise ValueError("suite verdict mismatch")
    calls = defaultdict(list)
    observed = set()
    tokens = 0
    for row in usage:
        if row.get("http_status") != 200 or set(row["tool_names"]) != {"get_order", "propose_cancel", "commit_cancel"}:
            raise ValueError("unexpected provider result")
        observed.add(row["case"])
        count = row["usage"]["total_tokens"]
        if type(count) is not int or count < 1:
            raise ValueError("invalid token count")
        tokens += count
        for action in row.get("model_tool_calls", []):
            calls[row["case"]].append({"tool": action["name"], "arguments": json.loads(action["arguments"])})
    if observed != {r["case_id"] for r in artifact["candidate_reports"]}:
        raise ValueError("missing model observation")
    if any(calls[r["case_id"]] != r["calls"] for r in artifact["candidate_reports"]):
        raise ValueError("provider tool calls disagree with independent evaluator")
    result = {"cases": gate["case_count"], "passes": gate["passes"]["candidate"],
              "requests": len(usage), "tool_calls": sum(map(len, calls.values())), "tokens": tokens}
    if result != {"cases": 6, "passes": 6, "requests": 19, "tool_calls": 13, "tokens": 14031}:
        raise ValueError("recorded trial counts differ")
    return result


if __name__ == "__main__":
    print(json.dumps(verify_capture(), indent=2))
