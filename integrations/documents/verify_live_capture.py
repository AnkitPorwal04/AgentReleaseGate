"""Offline cross-check observed provider output and unchanged native document scorer."""
import hashlib
import json
from pathlib import Path
from agent_release_gate.compare_external import load_report
from agent_release_gate.external_adapter import _pairs, _reject_constant
from .live_candidate import PROMPT
from .qualify import ROOT, MANIFEST_SHA256, qualify, load_pack

CAPTURE = ROOT / "captures/live-deepseek"


def verify(path=CAPTURE):
    manifest, _ = load_report(path / "manifest.json")
    observations, _ = load_report(path / "observations.json")
    candidate, ch = load_report(path / "candidate.json")
    baseline, bh = load_report(ROOT / "captures/reference.json")
    recorded, _ = load_report(path / "gate.json")
    if manifest["pack_sha256"] != MANIFEST_SHA256 or manifest["prompt_sha256"] != hashlib.sha256(PROMPT.encode()).hexdigest():
        raise ValueError("manifest mismatch")
    if manifest["planned_cases"] != 21 or manifest["max_requests"] != 21 or len(observations) != 21:
        raise ValueError("request count mismatch")
    outputs = {}
    tokens = 0
    for row in observations:
        if row["status"] != "observed" or row["http_status"] != 200 or row["case_id"] in outputs:
            raise ValueError("incomplete or duplicate provider evidence")
        outputs[row["case_id"]] = json.loads(row["raw_response"], object_pairs_hook=_pairs, parse_constant=_reject_constant)
        tokens += row["usage"]["total_tokens"]
    if outputs != candidate["documents"]:
        raise ValueError("model output does not match scored candidate")
    code, replay = qualify(baseline, candidate, load_pack())
    replay["input_sha256"] = {"baseline": bh, "candidate": ch}
    if code != 1 or replay != recorded or tokens != 17725:
        raise ValueError("native replay disagreement")
    return {"requests": len(observations), "tokens": tokens, **replay["candidate"], "decision": replay["decision"]}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
