#!/usr/bin/env bash
# Synthetic cross-domain controls: a true recorded MCP run plus native RAG exports.
set -euo pipefail
repo="${1:?upstream RAG repo}"
out="${2:?fresh output directory}"
mkdir -p "$out"
uv run --locked python - "$repo" "$out" <<'PY'
import json,pathlib,sys
repo,out=map(lambda p:pathlib.Path(p).resolve(),sys.argv[1:])
cap=pathlib.Path("integrations/deepagents/captures/mcp-suite").resolve()
inputs=repo/"integration/examples/ragas"
def plan(candidate):
    return {"schema_version":1,"release_id":"synthetic-recorded-control",
            "packs":[{"id":"retail","kind":"mcp-suite","report":str(cap/"suite.json"),"baseline":str(cap/"reference.json")},
                     {"id":"knowledge","kind":"rag-exact","repo":str(repo),"baseline":str(inputs/"baseline.jsonl"),
                      "candidate":str(candidate),"pages":str(inputs/"handbook.txt")}]}
for name, candidate in (("pass",inputs/"baseline.jsonl"),("regression",inputs/"candidate.jsonl"),("blocked",out/"absent.jsonl")):
    with (out/f"{name}-plan.json").open("x") as f: json.dump(plan(candidate),f)
PY
for pair in pass:0 regression:1 blocked:2; do
  variant="${pair%:*}"; expected="${pair#*:}"
  set +e
  uv run --locked python -m agent_release_gate.release_plan --plan "$out/$variant-plan.json" --out "$out/$variant-report.json" --junit "$out/$variant.xml"
  actual=$?
  set -e
  test "$actual" = "$expected"
done
uv run --locked python - "$out" <<'PY'
import json,pathlib,sys,xml.etree.ElementTree as ET
out=pathlib.Path(sys.argv[1])
a,b,c=[json.loads((out/f"{name}-report.json").read_text()) for name in ("pass","regression","blocked")]
assert [r["decision"] for r in (a,b,c)]==["fixture_gate_pass","regression","blocked"]
assert all(r["packs"][0]["exit_code"]==0 and r["release_authorized"] is False for r in (a,b,c))
assert ET.parse(out/"regression.xml").getroot().get("failures")=="1"
assert ET.parse(out/"blocked.xml").getroot().get("errors")=="1"
PY
echo "PASS: complete two-domain plan qualifies, rejects regression, and blocks missing evidence"
