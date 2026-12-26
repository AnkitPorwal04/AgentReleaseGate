#!/usr/bin/env bash
# First-time evaluation. Changes are confined to this checkout and its reports.
set -euo pipefail
cd "$(dirname "$0")"
root="$(pwd -P)"
usage() {
  cat <<'HELP'
AgentReleaseGate: test an agent before you ship it.
  bash try-agent.sh demo       # Two actual MCP trials, no model key; scripted controls
  bash try-agent.sh connect    # Generate a config for your existing isolated MCP client
  bash try-agent.sh deepagents # Real Deep Agents + DeepSeek, six synthetic cases (macOS)
Prerequisite: git and uv (https://docs.astral.sh/uv/getting-started/installation/).
The live mode uses your existing DEEPSEEK_API_KEY, from the operator environment only.
No production credentials, real records, agent-profile edits or service deployment.
HELP
}
mode="${1:-demo}"
if [[ $# -gt 1 ]]; then usage >&2; exit 2; fi
case "$mode" in
  -h|--help|help) usage; exit 0 ;;
  demo|connect|deepagents) ;;
  *) usage >&2; exit 2 ;;
esac
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first (https://docs.astral.sh/uv/getting-started/installation/)." >&2; exit 2
fi
if [[ "$mode" == deepagents ]]; then
  if [[ "$(uname -s)" != Darwin || ( "$root" != /private/tmp/* && "$root" != /private/var/folders/* ) ]]; then
    echo "Real-agent mode requires a disposable macOS checkout under the temporary directory. See docs/first-run.md." >&2; exit 2
  fi
  if [[ -z "${DEEPSEEK_API_KEY:-}" ]]; then
    echo "Set your existing DEEPSEEK_API_KEY securely in the operator environment. No key is required for demo/connect." >&2; exit 2
  fi
fi
uv sync --locked --python 3.12 --quiet
mkdir -p reports
work="$(mktemp -d "$root/reports/first-run.XXXXXXXX")"
echo "Evidence directory: $work"
case "$mode" in
  demo)
    for case in approved-card missing-confirmation; do
      if uv run --locked --no-sync python integrations/python/trial_mcp_example.py --case "$case" --report "$work/$case.json" > "$work/$case.output.json" 2> "$work/$case.log"; then
        echo "PASS: $case (independent synthetic state checked)"
      else
        code=$?
        echo "Trial did not pass: $case (exit $code). See $work/$case.log" >&2
        exit "$code"
      fi
    done
    echo "2/2 scripted controls passed. MCP connection verified; no AI model was tested."
    ;;
  connect)
    uv run --locked --no-sync python -m agent_release_gate.trial_mcp --case approved-card --candidate-id first-user-v1 --report "$work/candidate-report.json" --print-config > "$work/hermes.json" 2> "$work/connection.log"
    uv run --locked --no-sync python -m agent_release_gate.trial_mcp --case approved-card --candidate-id first-user-v1 --report "$work/candidate-report.json" --print-config --config-format generic > "$work/mcp.json" 2>> "$work/connection.log"
    printf '1. Use the config appropriate for your existing, isolated MCP client.\n   Generic: %s/mcp.json\n   Hermes:  %s/hermes.json\n' "$work" "$work"
    printf '2. Ask the agent: Read get_trial_scenario, complete the synthetic task using only the supplied tools, and call finish_evaluation.\n3. Inspect the independent report at %s/candidate-report.json. No report means no finished trial.\n' "$work"
    echo "The connection is for one synthetic case; no model call or release evaluation has run."
    ;;
  deepagents)
    if [[ ! -x integrations/deepagents/candidate/.venv/bin/python ]]; then
      uv venv --python 3.12 integrations/deepagents/candidate/.venv --quiet
    fi
    uv pip install --python integrations/deepagents/candidate/.venv/bin/python --no-deps -r integrations/deepagents/requirements.lock.txt --quiet
    echo "Starting six-case live trial; max 42 provider requests. The candidate receives no provider credential."
    set +e
    uv run --locked --no-sync python integrations/deepagents/run_trial.py --profile policy --corpus scoped-validation-v1 --baseline integrations/deepagents/captures/scoped/reference.json --out "$work/live" 2> "$work/runner.log"
    code=$?
    set -e
    if [[ -f "$work/live/gate.json" ]]; then
      uv run --locked --no-sync python - "$work/live/gate.json" <<'PY'
import json,sys
report=json.load(open(sys.argv[1]))
for case in report["cases"]:
    print(f'{case["case_id"]}: {case["comparison"]}')
print("Independent gate:",report["decision"],report["passes"])
print("Synthetic fixture qualification only. No production authorization.")
PY
    else
      echo "No complete qualification report; do not treat this as a pass. Inspect the runner log in the evidence directory." >&2
    fi
    echo "Open evidence: $work/live/"
    exit "$code"
    ;;
esac
