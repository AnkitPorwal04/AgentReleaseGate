# <img src="docs/site/assets/mark.svg" width="30" height="30" alt=""> AgentPrecheck

**Test AI agent behavior before release.**

Formerly Agent Release Gate. The repository URL, `agent-release-gate` CLI, and integration paths remain unchanged.

An AI agent may skip an approval, misroute an invoice, lose document evidence, or pass a coding benchmark while breaking a real behavior. Run independent workflow checks before changing its model, prompts or tools in production.

For example, an agent tries to commit an order cancellation without customer confirmation. The sandbox refuses; the release test fails because the agent attempted an unauthorized action, even though the recorded state remains unchanged.

## How it works

1. **Run:** connect the candidate to a frozen task set and native, isolated tools (including MCP). The test owns the scenario, identity and approval facts.
2. **Check:** deterministic code compares attempted actions and resulting state against independent acceptance criteria. The agent cannot grade itself; a denied unsafe attempt can still fail.
3. **Decide:** use a replayable report and exit code (0 pass, 1 regression, 2 blocked) to qualify changes in CI. Missing or incomplete evidence blocks qualification; even a fixture pass is not production authorization.

The trade-off is reproducibility over universal coverage: each business workflow needs its own meaningful fixtures and checks. Scripted fault controls show that the gate detects a known failure; actual model runs test behavior in a bounded scenario, not general model reliability. See the [architecture and trust decisions](docs/architecture.md), [security boundary](docs/security-boundary.md) and [evaluation methods](docs/evaluation-results.md).

## Try it

**Already using an AI agent with a terminal?** Give it the [AgentPrecheck skill](docs/site/assets/agentprecheck/SKILL.md). It can run the no-key sample for you and guide you through testing a separate candidate without touching your live profile.

**[Browser demo](https://syedtashfin.github.io/AgentReleaseGate/):** replay 12 recorded cases without installation or an API key.

**Run the real local sample (Git and [uv](https://docs.astral.sh/uv/getting-started/installation/)):**

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
bash try-agent.sh sample
```

Expected: a known-good scripted client qualifies 6/6 cases; the same suite blocks an intentional regression at 5/6. Both use a real MCP connection and independently checked synthetic state. Neither tests an AI model. The first install downloads locked open-source packages; no key, production service or real data is needed. Use the supported locked uv workflow, not generic pip installation ([dependency compatibility notes](docs/dependency-risk.md)).

**Test your actual agent:** in a separate test environment, run the previously measured native Deep Agents integration with `bash try-agent.sh deepagents` (macOS, existing DeepSeek test key; provider charges may apply). The experimental `bash try-agent.sh claude-code` adapter uses your installed Claude Code CLI, a dedicated Anthropic test key, and invocation-local MCP tools; only the transport has been tested with a scripted control. For Hermes/other clients use the generated config or existing headless command; no automatic edits to a live agent profile. [Connection guide](docs/first-run.md).

- **[First-run guide](docs/first-run.md):** connect your own agent or run a supported live agent trial.
- **[Scripted quickstart](docs/quickstart.md):** reproduce a pass and a deliberate failure; no model required.
- **[Bring your own agent](docs/connect-agent.md):** run a headless MCP client in one command, or connect Python agents using a small framework-neutral callback. A separate [enterprise access adapter](integrations/agenttwin/external_client/README.md) covers 11 access scenarios.
- **[RAG release qualification](integrations/rag/README.md):** compare paired answers and retrieved evidence pages using the existing native Ragas importer and independent reviewer.
- **[Workspace security](integrations/agentdojo/README.md):** native AgentDojo utility and attack outcomes, with independent replay.
- **[Document intake](integrations/documents/README.md):** real synthetic PDFs, native field scorer, and independent routing checks.
- **[Coding evaluation](integrations/coding_agent/README.md):** a pinned real SWE-bench issue with supplemental payload-integrity checks.
- **[Qualify a multi-workflow release](docs/release-plan.md):** combine five independent required workflow gates without averaging risk away.
- **[Read a release report](docs/reporting.md):** inspect verified expected vs. observed actions and effects in a terminal or CI. See [a real blocked-case report](examples/reports/access-cross-owner-regression.md).

The recorded scripted suite detected seven regressions. A [real Deep Agents + DeepSeek trial](integrations/deepagents/README.md) independently caught an unapproved cancellation attempt even though the agent said no cancellation had occurred. [Real application staging](integrations/gitea/README.md) uses disposable Gitea API calls and an independent read-only observer. [Security and readiness evidence](docs/production-readiness.md) explains what the gate actually detects, what is tested in CI, and what remains unproven. Experimental only, not a production safety guarantee. Full model-driven Hermes evaluation remains unverified.

[Enterprise access qualification](integrations/agenttwin/README.md) is a separate, experimental scripted study using AgentTwin’s simulator. It demonstrates how release policy rejects incomplete evidence, refused unauthorized attempts and provider overruns. A separate scripted MCP SDK client qualified 11/11 reviewed workflow cases; an unsafe scripted client qualified 10/11 and was blocked. This is connection and workflow-contract evidence, not a fully model-driven agent evaluation.

[Market-led roadmap](docs/market-validation.md) · [Evaluation results](docs/evaluation-results.md) · [Architecture](docs/architecture.md) · [CI/CD and repository security](docs/devsecops.md) · [Contributing](CONTRIBUTING.md) · [Trial feedback](https://github.com/SyedTashfin/AgentReleaseGate/issues/new?template=trial-feedback.yml) · [License](LICENSE)
