# Qualify a release across multiple workflows

A product team may ship several AI workflows together: an action-taking customer agent and a knowledge assistant, for example. Both need their own independent oracle. Do not average a passing cancellation test with an incorrect compliance answer.

The operator writes a small versioned release plan with a release identifier and explicit required packs. The local coordinator invokes only registered reviewers, not an arbitrary shell command. It replays the full MCP artifact and runs the pinned RAG evidence reviewer on the actual paired exports. Every pack returns its independent status and case-specific reasons. A single valid regression makes the release plan a regression; an incomplete or invalid pack blocks the whole qualification. Passing a synthetic plan never authorizes production rollout.

## Example

Save this as `release-plan.json` in the project root (replace the RAG paths with your own trusted paired inputs):

```json
{
  "schema_version": 1,
  "release_id": "release-2026-12-26",
  "packs": [
    {
      "id": "retail",
      "kind": "mcp-suite",
      "report": "integrations/deepagents/captures/mcp-suite/suite.json",
      "baseline": "integrations/deepagents/captures/mcp-suite/reference.json"
    },
    {
      "id": "knowledge",
      "kind": "rag-exact",
      "repo": "/tmp/rag-bench",
      "baseline": "/tmp/rag-bench/integration/examples/ragas/baseline.jsonl",
      "candidate": "/tmp/rag-bench/integration/examples/ragas/candidate.jsonl",
      "pages": "/tmp/rag-bench/integration/examples/ragas/handbook.txt"
    }
  ]
}
```

```bash
uv run --locked python -m agent_release_gate.release_plan \
  --plan release-plan.json --out reports/release-plan.json --junit reports/release-plan.xml
```

In this example the knowledge pack fails and the overall release plan returns exit 1, even though the retail pack qualified. Missing a required pack's input yields exit 2. A valid plan where every required pack passes yields exit 0. The output retains the plan hash, pack input hashes, domain decisions and reasons, plus an optional JUnit report. The release identity is operator-declared metadata, not signed proof of model provenance.

## Reproduce the synthetic cross-domain controls

Clone the [PageIndex RAG Bench](https://github.com/SyedTashfin/pageindex-rag-bench) repository as in the [RAG guide](../integrations/rag/README.md), then:

```bash
bash integrations/rag/qualify_plan.sh /tmp/rag-bench "$(mktemp -d)"
```

This checks three outcomes against a real recorded synthetic MCP run and the upstream Ragas fixture pair: all pass, RAG regression despite retail pass, and blocked missing evidence. These are integration controls, not three customer releases.

The coordinator registers five pack kinds: `mcp-suite`, `rag-exact`, `document-intake` (baseline/candidate predictions), `agentdojo-workspace` (candidate action trace, pinned separate reviewer installed), and `coding-reviewed` (pinned archive and reviewed candidate patch; macOS sandbox required). Other business workflows must supply their own reviewed domain oracle and evidence contract; never reinterpret an unrelated test score as an action-state, document or coding pass. Use the individual native pack entry points for standalone CI or finer-grained diagnostics. Run customer evaluation data and reports in an appropriately isolated environment, locally or in a trusted CI system. No private artifact upload is requested.

## Five-domain local rehearsal (macOS)

Install the pinned standalone AgentDojo reviewer, obtain the source archive using the [coding instructions](../integrations/coding_agent/README.md), and ensure the RAG clone is available.

```bash
(cd integrations/agentdojo && uv sync --locked --python 3.12)
bash integrations/qualify_five.sh /tmp/rag-bench /tmp/requests-3362.tar.gz "$(mktemp -d)"
```

Actual [positive control](../examples/release-plans/pass.json) qualified all five packs. The [regression control](../examples/release-plans/regression.json) used the real recorded 21-document DeepSeek extraction outputs and original upstream coding gold patch; both failed while retail, knowledge and workspace passed. The coordinator blocked the release plan. This is a mixed synthetic evidence rehearsal, not a single customer/product deployment or a claim that one model solved every domain.
