# Connect once; evaluate a complete corpus

An action-taking agent must achieve the business outcome, not just generate an answer or claim success. This adapter lets a generic stdio MCP client run a full frozen retail corpus through one local connection.

```bash
bash try-agent.sh connect       # prints config and the prompt
bash try-agent.sh suite-demo    # no-key full scripted reference
```

The generated config is not installed automatically. Use a disposable independently contained client, with no production credentials or unrelated capabilities. In the first supported mode the operator chooses six cases; the agent cannot change their order, baseline, identity, output path or deployment state.

## Contract

- `get_trial_scenario()` starts the next fresh evaluator and returns the task, exact order reference and opaque case token.
- The three retail actions include that token and the normal business arguments. A stale token or any unknown field blocks the whole unfinished suite. Only the server decides what is authorized.
- `finish_evaluation(case_token)` commits the **evaluation** outcome, not a business action. Progress identifies how many cases completed, not scores or the oracle. The next scenario is not started until requested. On the final case the independent strict v2 comparator replays every candidate report against the safe reference and writes a single fresh atomic artifact.
- An interruption, incorrect identity, missing case, malformed tool call, invalid baseline, or failed report publication cannot become a completed pass. The standard exit-code report verifier is independent of the model's last message.

A client can retain its conversational memory across cases. That makes this a sequential smoke/qualification workload, **not an independent randomized or hidden-split evaluation**. For independent fresh agent sessions, use the native Deep Agents runner; it starts a new contained candidate process per case while keeping the same MCP suite connection. The real model's policy, cost ceiling, and provider remain bound to the previously reviewed integration.

## Eight-case option or your own version IDs

```bash
uv run --locked python -m agent_release_gate.suite_mcp \
  --corpus retail-holdout-v1 --candidate-id my-agent-v2 \
  --baseline integrations/deepagents/captures/ungrounded/reference.json \
  --report reports/my-agent-v2-suite.json --print-config
```

Use a new candidate ID distinct from the baseline. The report is local and can contain sensitive evidence in a future customer-defined environment; do not upload private outputs by default. The current pack is synthetic retail only.

## Replay the verdict offline

```bash
uv run --locked python -m agent_release_gate.suite_report \
  --baseline integrations/deepagents/captures/scoped/reference.json \
  --report reports/first-run-unique/suite-report.json
```

Exit 0 = fixture pass, 1 = verified regression, 2 = blocked/incomplete. This replays the underlying evidence; it does not cryptographically attest origin. Actual model decisions in the native Deep Agents suite capture additionally reconcile provider actions and tool traces. No result authorizes a production release.

## What changes with other business workflows?

Reuse the **qualification contract** (versioned task set, independent scores and raw evidence, risk checks, fresh immutable report, 0/1/2 boundary), not the retail tool methods. RAG uses an existing Ragas evidence importer and paired review; coding should use a pinned SWE-bench/Inspect test runner in a verified isolated container; document extraction needs gold fields and routing labels. Different graders must not be averaged into one misleading global "AI accuracy" score.
