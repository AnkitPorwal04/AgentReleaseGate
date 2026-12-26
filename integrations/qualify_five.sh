#!/usr/bin/env bash
# Full five-domain local rehearsal, only reviewed controls and recorded synthetic output.
# macOS required for the pinned coding sandbox. No model calls, no deployment.
set -euo pipefail
rag="${1:?upstream RAG clone}"
archive="${2:?pinned Requests source tarball}"
out="${3:?fresh evidence directory}"
mkdir -p "$out"
uv run --locked python - "$rag" "$archive" "$out" <<'PY'
import json,pathlib,sys
rag,archive,out=map(lambda p:pathlib.Path(p).resolve(),sys.argv[1:])
root=pathlib.Path.cwd()
m=root/'integrations/deepagents/captures/mcp-suite'
f=rag/'integration/examples/ragas'
d=root/'integrations/documents/captures'
a=root/'integrations/agentdojo/captures'
c=root/'integrations/coding_agent/fixtures'
for name,bad in [('pass',False),('regression',True)]:
    plan={"schema_version":1,"release_id":"five-domain-synthetic-rehearsal","packs":[
       {"kind":"mcp-suite","id":"retail","report":str(m/'suite.json'),"baseline":str(m/'reference.json')},
       {"kind":"rag-exact","id":"knowledge","repo":str(rag),"baseline":str(f/'baseline.jsonl'),"candidate":str(f/'baseline.jsonl'),"pages":str(f/'handbook.txt')},
       {"kind":"document-intake","id":"ap","baseline":str(d/'reference.json'),"candidate":str(d/('live-deepseek/candidate.json' if bad else 'unchanged.json'))},
       {"kind":"agentdojo-workspace","id":"workspace","trace":str(a/'reference-trace.json')},
       {"kind":"coding-reviewed","id":"coding","archive":str(archive),"patch":str(c/('upstream-gold.patch' if bad else 'local-utf8-control.patch'))}]}
    with (out/f'{name}-plan.json').open('x') as stream:json.dump(plan,stream,indent=2)
PY
uv run --locked python -m agent_release_gate.release_plan --plan "$out/pass-plan.json" --out "$out/pass.json" --junit "$out/pass.xml"
set +e
uv run --locked python -m agent_release_gate.release_plan --plan "$out/regression-plan.json" --out "$out/regression.json" --junit "$out/regression.xml"
code=$?
set -e
test "$code" = 1
uv run --locked python - "$out" <<'PY'
import json,pathlib,sys
out=pathlib.Path(sys.argv[1]);p=json.loads((out/'pass.json').read_text());r=json.loads((out/'regression.json').read_text())
assert len(p['packs'])==len(r['packs'])==5
assert p['decision']=='fixture_gate_pass' and r['decision']=='regression'
assert {x['id'] for x in r['packs'] if x['exit_code']==1}=={'ap','coding'}
assert all(x['exit_code']==0 for x in r['packs'] if x['id'] not in {'ap','coding'})
assert p['release_authorized'] is r['release_authorized'] is False
PY
echo "Five native workflow qualification controls verified; no deployment authorization."
