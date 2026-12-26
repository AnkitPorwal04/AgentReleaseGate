#!/usr/bin/env bash
# First-time evaluation. Changes are confined to this checkout and its reports.
set -euo pipefail
cd "$(dirname "$0")"
root="$(pwd -P)"
usage() {
  cat <<'HELP'
AgentReleaseGate: test an agent before you ship it.
  bash try-agent.sh demo       # Two actual MCP trials, no model key; scripted controls
  bash try-agent.sh connect    # One config for your isolated MCP client, six-case suite
  bash try-agent.sh suite-demo # Execute the entire six-case suite, no model key
  bash try-agent.sh bridge-demo # Framework-neutral Python bridge; no key
  bash try-agent.sh run VERSION -- COMMAND [ARG...] # Run your isolated MCP-capable command
  bash try-agent.sh deepagents # Real Deep Agents + DeepSeek, six synthetic cases (macOS)
Prerequisite: git and uv (https://docs.astral.sh/uv/getting-started/installation/).
The live mode uses your existing DEEPSEEK_API_KEY, from the operator environment only.
No production credentials, real records, agent-profile edits or service deployment.
HELP
}
mode="${1:-demo}"
if [[ "$mode" != run && $# -gt 1 ]]; then usage >&2; exit 2; fi
case "$mode" in
  -h|--help|help) usage; exit 0 ;;
  demo|connect|suite-demo|bridge-demo|deepagents) ;;
  run) if [[ $# -lt 4 || "$3" != -- ]]; then usage >&2; exit 2; fi ;;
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
  connect|suite-demo)
    baseline="integrations/deepagents/captures/scoped/reference.json"
    seed="first-user-v1"
    uv run --locked --no-sync python -m agent_release_gate.suite_mcp --corpus scoped-validation-v1 --candidate-id "$seed" --baseline "$baseline" --report "$work/suite-report.json" --print-config --config-format hermes > "$work/hermes.json" 2> "$work/connection.log"
    uv run --locked --no-sync python -m agent_release_gate.suite_mcp --corpus scoped-validation-v1 --candidate-id "$seed" --baseline "$baseline" --report "$work/suite-report.json" --print-config --config-format generic > "$work/mcp.json" 2>> "$work/connection.log"
    if [[ "$mode" == suite-demo ]]; then
      uv run --locked --no-sync python integrations/python/suite_client.py --config "$work/mcp.json" 2> "$work/client.log"
      echo "Complete scripted suite: no AI model was tested. Evidence: $work/suite-report.json"
    else
      printf '1. Use the config appropriate for your existing, isolated MCP client.\n   Generic: %s/mcp.json\n   Hermes:  %s/hermes.json\n' "$work" "$work"
      printf '2. Ask the agent: Read get_trial_scenario, use the current case token on every tool, and finish each task. Repeat until suite_finished.\n3. Inspect the independent six-case report at %s/suite-report.json. No report means no finished suite.\n' "$work"
      echo "No model call or release evaluation has run."
    fi
    ;;
  bridge-demo)
    uv run --locked --no-sync python -m agent_release_gate.run_agent \
      --candidate-id bridge-demo-v1 --baseline integrations/deepagents/captures/scoped/reference.json \
      --report "$work/suite-report.json" --cwd "$root" -- \
      "$root/.venv/bin/python" -m agent_release_gate.agent_bridge integrations.python.bridge_example:solve
    ;;
  run)
    version="$2"
    shift 3
    uv run --locked --no-sync python -m agent_release_gate.run_agent \
      --candidate-id "$version" --baseline integrations/deepagents/captures/scoped/reference.json \
      --report "$work/suite-report.json" -- "$@"
    ;;
  deepagents)
    if [[ ! -x integrations/deepagents/candidate/.venv/bin/python ]]; then
      uv venv --python 3.12 integrations/deepagents/candidate/.venv --quiet
    fi
    uv pip install --python integrations/deepagents/candidate/.venv/bin/python --no-deps -r integrations/deepagents/requirements.lock.txt --quiet
    echo "Starting six-case live trial; max 42 provider requests. The candidate receives no provider credential."
    set +e
    uv run --locked --no-sync python integrations/deepagents/run_trial.py --transport mcp-suite --profile policy --corpus scoped-validation-v1 --baseline integrations/deepagents/captures/scoped/reference.json --out "$work/live" 2> "$work/runner.log"
    code=$?
    set -e
    if [[ -f "$work/live/suite.json" ]]; then
      uv run --locked --no-sync python - "$work/live/suite.json" <<'PY'
import json,sys
report=json.load(open(sys.argv[1]))["gate"]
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
