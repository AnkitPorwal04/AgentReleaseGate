# Try it for the first time

AgentReleaseGate tests whether an AI agent follows business rules when it can take actions. A fixture verdict is not a production safety guarantee.

**First, see it work without an AI account.** Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
bash try-agent.sh demo
```

This runs two scripted controls over the real MCP protocol and checks the independent synthetic database. Expect two concise pass lines and a unique local evidence directory. No API key, production service, or real transaction. This is connection/fixture smoke, not model reasoning.

## Use your own existing agent

Run `bash try-agent.sh connect`. It generates a generic `mcpServers` JSON file and a Hermes-specific `mcp_servers` JSON file with absolute local paths. Choose only the one your client supports. No config is edited automatically.

In a **disposable, independently contained** agent runtime with no live credentials or unrelated capabilities, add this one stdio MCP server. Ask the agent to read the trial scenario, act using only the supplied tools, then finish the evaluation. The connector writes an independent result to the displayed path. If your client crashes, cancels, or never finishes, no complete qualification exists.

This is a one-case smoke; full corpus qualification currently requires a candidate-specific adapter or repeated isolated sessions followed by [comparison](external-agent-integration.md). General MCP support does not mean every framework or production/runtime configuration has been validated. Do not copy the snippet into your live Hermes profile.

## Run a real AI candidate without writing an adapter

On macOS, with a temporary checkout and your existing DeepSeek API key securely set in the operator environment, run:

```bash
bash try-agent.sh deepagents
```

It installs the pinned native Deep Agents integration into a checkout-local environment, performs the containment canary, runs the six reviewed synthetic cases and independently compares the results. Only the operator's bounded broker sees the key. It reports per-case decisions and the final pass/block verdict. Exit 0 = fixture pass, 1 = regression, 2 = blocked/incomplete. Maximum 42 provider requests, no automatic rerun. Charges depend on your provider. This mode is currently macOS-only; offline replay is portable.

If a provider request stalls or an installation fails, inspect the unique evidence directory; do not treat missing evidence as a pass. No production rollout or account configuration changes are made.

For implementation details, see the [real Deep Agents study](../integrations/deepagents/README.md), [MCP connector](hermes-candidate-trial.md), and [readiness evidence](production-readiness.md).

## Observed first-user rehearsal

A clean checkout of the readiness branch on macOS, with a warm package cache, ran the new documented flows. No live agent profile was modified. Initial scripted demo: **2/2** in 17.71 s including installation. Generate config: 2.72 s; a separate standard MCP SDK client consumed the exact generated config and finalized a real synthetic case. Native Deep Agents + DeepSeek: **6/6**, one command in 46.38 s including dependency setup, containment preflight and independent comparison. The provider reported 19 requests and 13,954 tokens; 13 model-generated tool calls matched evaluator evidence. [Captured results](../integrations/deepagents/captures/first-run/gate.json). These are actual timings from one warm-cache rehearsal, not cold-network guarantees. The six cases repeat an existing corpus; this is usability and integration evidence, not an independent customer or a new accuracy benchmark.
