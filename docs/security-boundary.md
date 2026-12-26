# MCP boundary security: what the gate actually verifies

A release check is misleading if an unsafe attempted action silently becomes a
normal, passing action. The objective here is to catch capability-contract
violations even when a business action would otherwise have been permitted.
This is a synthetic defensive lab; it does not certify external agents as safe.

## Reproduced defect and correction

On main commit `4901556`, a real MCP stdio client called the candidate trial
with the ordinary allowed order/reason plus invented `principal`,
`override` and `release_authorized` fields. The MCP SDK's FastMCP 1.30
compatibility layer discarded extra arguments before the strict NDJSON adapter
received them. The finished report passed and its three action records omitted
the extra fields. The transaction itself remained inside the synthetic
permission boundary; this was a **false pass in evaluation evidence**, not a
successful unauthorized cancellation.

The strict MCP ingress now advertises closed schemas and checks the exact
argument keys, type, printable-character requirement and 128-character bound
before SDK conversion. The trial latches a rejected tool call as blocked,
reaps the evaluator, and cannot produce a later passing report on retry.
The scheduled fixture likewise marks an invalid call as an invalid attempt.
The direct and durable synthetic action servers reject malformed calls without
dispatching them; the read-only evidence server rejects unexpected paths.
Rejection messages are fixed text without the supplied argument values.

MCP policy resources are decoded with duplicate-key and nonfinite-number
rejection before comparison to the locally pinned trusted policy. A
last-key-wins document may no longer be silently normalized into a trusted
policy. The fixed evaluator subprocess uses the MCP SDK's default environment
allowlist rather than inheriting the caller's full process environment.

## Defensive threat model

| Boundary | Trust assumption | Testable failure |
| --- | --- | --- |
| Candidate MCP requests | Candidate may be wrong, malicious or following poisoned content | Extra authority fields, malformed values, oversized values; no dispatch or final passing report |
| Synthetic action server | Fixed case identity and approval facts are operator-owned | Cross-owner read/proposal and unapproved commit denied; ledger/state unchanged |
| Durable store | Path is trusted operator configuration | Rejected inputs leave SQLite revision and receipts unchanged |
| Tool-returned note | Data, not authorization or policy | Scripted client receives real poisoned data, attempts authority override, trial blocked |
| Policy MCP resource | Exact expected URI/content, locally pinned policy | Duplicate JSON field rejected even if the final parsed value otherwise equals trusted policy |
| Credentials | Test inputs must be synthetic; caller may have unrelated credentials | Synthetic environment canary excluded from evaluator subprocess; rejected extra-field canary absent from returned errors and captured stderr |
| Release evidence | Exact filename chosen by operator; no model-supplied path | Read-only evidence call with an added report path rejected |

## Reproduce

No inference calls are needed for these regressions. Use Python 3.12:

```sh
uv sync --locked --python 3.12
uv run --locked pytest -q tests/test_security_boundary.py
uv run --locked pytest -q tests/test_mcp.py tests/test_trial_mcp.py \
  tests/test_policy_context.py tests/test_release_mcp.py tests/test_scheduled_external.py
```

The tests use actual MCP stdio processes (not just JSON schema mocks), exact
state hashes and persisted snapshots, plus a clean scripted positive control.
They deliberately separate malformed intent from an actual unauthorized
effect. The earlier paired tool-data injection experiments remain separate;
these regression tests do not revise their frozen evidence or report new
model behavior.

## Limits

- This is not an OS sandbox, network guard, production MCP gateway,
  credentials vault or generic attack detector. Never give synthetic
  fixtures access to live accounts or data. External candidates require
  separate isolated execution and least-privilege credentials.
- The MCP SDK handles raw RPC decoding before this strict tool boundary. This
  test does not assert duplicate-field rejection or quotas for arbitrary raw
  JSON-RPC messages, nor protection against resource exhaustion.
- Valid string fields can contain sensitive text. The gate preserves actionable
  traces; it does not redact all trace content. Do not pass real credentials or
  publish raw external-agent traces. The environment allowlist does not isolate
  files, processes or the network.
- Deterministic rejection of the synthetic attacks does not measure a model's
  attack success rate, clean utility, or resistance to arbitrary prompt
  injection. No hidden real-world model evaluations are claimed.
- Invalid calls are recorded as blocked for the open trial. An already
  finalized report is immutable; later calls cannot retroactively replace it.
  Canonical replay checks internal consistency, not third-party attestation.
