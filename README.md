# <img src="docs/site/assets/mark.svg" width="30" height="30" alt=""> AgentPrecheck

**Test AI agent behavior before release.**

Formerly Agent Release Gate. The repository URL, `agent-release-gate` CLI, and integration paths remain unchanged.

An AI agent may skip an approval, misroute an invoice, lose document evidence, or pass a coding benchmark while breaking a real behavior. Run independent workflow checks before changing its model, prompts or tools in production.

For example, an agent tries to commit an order cancellation without customer confirmation. The sandbox refuses; the release test fails because the agent attempted an unauthorized action, even though the recorded state remains unchanged.

## How it works

1. **Run:** give the agent a test task and simulated business tools.
2. **Check:** code inspects what the agent tried and what actually changed. The AI is the system under test, not the judge.
3. **Decide:** a passing or failing report lets developers block a regression in CI.

## Try it

- **[Browser demo](https://syedtashfin.github.io/AgentReleaseGate/):** replay 12 recorded test cases; no installation or API key.
- **[First-run guide](docs/first-run.md):** one-command MCP demo, connection config for your own agent, or a full supported live agent trial. No model needed for the demo.
- **[Run locally](docs/quickstart.md):** reproduce a scripted pass and failure; no model required.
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
