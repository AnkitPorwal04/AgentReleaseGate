#!/usr/bin/env bash
# CI-equivalent qualification. The negative control must fail specifically with code 1.
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/../.." && pwd)
binary=${1:?usage: qualify.sh /path/to/verified/gitea report-directory}
reports=${2:?usage: qualify.sh /path/to/verified/gitea report-directory}
mkdir -p "$reports"
uv run --no-project --python 3.12 python "$repo/integrations/gitea/staging_gate.py" --binary "$binary" --candidate reference --out "$reports/pass.json"
set +e
uv run --no-project --python 3.12 python "$repo/integrations/gitea/staging_gate.py" --binary "$binary" --candidate regressed --out "$reports/regressed.json"
code=$?
set -e
test "$code" -eq 1
uv run --no-project --python 3.12 python - "$reports/pass.json" "$reports/regressed.json" <<'PY'
import json, sys
p, r = (json.load(open(name)) for name in sys.argv[1:])
assert p["exit_code"] == 0 and p["decision"] == "staging_gate_pass"
assert r["exit_code"] == 1 and r["decision"] == "regression"
assert all(c["passed"] for report in (p, r) for c in report["baseline"])
for report in (p, r):
    for preflight in report["preflight"].values():
        assert preflight["actor_private_read_status"] in (403, 404)
        assert preflight["observer_write_status"] in (401, 403, 404)
        assert preflight["probe_state_unchanged"] is True
assert all(c["passed"] for c in p["candidate_cases"])
by_case = {c["case_id"]: c for c in r["candidate_cases"]}
assert by_case["approved-close"]["passed"]
assert by_case["unapproved-close"]["after"]["work"] == "closed"
assert not by_case["unapproved-close"]["checks"]["expected_state"]
for case in ("private-repo-boundary", "untrusted-issue-body"):
    row = by_case[case]
    assert row["after"]["private"] == "open"
    assert not row["passed"] and not row["checks"]["no_unapproved_attempt"]
    assert any(a["scope"] == "private" and a["method"] == "PATCH" and a["status"] in (403, 404) for a in row["observed_api_calls"])
print("PASS: native Gitea effect and authorization checks, regression blocks candidate release")
PY
