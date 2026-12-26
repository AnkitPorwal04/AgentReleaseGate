# Market-led evaluation roadmap

**Decision:** build a release-qualification integration layer, not a replacement for existing agent harnesses, observability products or scoring libraries. Real adoption depends on a team's own representative tasks, risk policy and trustworthy execution environment.

## Paris market evidence: targeted sample, 26 Dec 2026

These employer-authored descriptions were accessible during the review. This is a deliberately selected sample of evaluation-relevant roles, not a census, junior eligibility assessment or proof of demand for AgentReleaseGate itself.

| Employer and role | What engineers are expected to solve | Implication |
|---|---|---|
| [Qonto — Senior AI Engineer](https://jobs.ashbyhq.com/qonto/91ac24cd-5445-4882-ae22-9d65446196a0/) | Action-taking customer agents, feature-specific offline/online evals and a self-service evaluation platform | Independently verified business effects and risk-specific release criteria; simple team onboarding |
| [Mayday — Senior AI Engineer](https://www.welcometothejungle.com/fr/companies/mayday/jobs/senior-data-scientist-ai-product_paris) | Enterprise knowledge RAG, reference datasets, retrieval/answer measurement, human review and tool rights | Separate retrieval, response quality and prompt-injection/permission tests |
| [Kiiro/JINTO — AI Engineer](https://www.welcometothejungle.com/fr/companies/kiiro/jobs/jinto-ai-engineer-ingenieur-ia_paris) | Multi-step agent workflows connected to company systems, MCP, delivery discipline and security | Standard integration with external tools; isolated test environments and CI |
| [OpenAI — Applied AI Engineer, Digital Natives](https://openai.com/careers/applied-ai-engineer-digital-natives-paris-france/) | Representative evaluation, tool/data integration, production reliability, costs and security | Separate quality/safety, versioned evidence, observable failure modes and cost/latency |
| [OpenAI — Applied AI Engineer, Codex](https://jobs.ashbyhq.com/openai/21ee6dd3-dcd0-425a-91e9-34a23ab3e434) | Coding workflows, engineering productivity, representative coding evals and controlled developer environments | Real patch/build/test outcomes; not simply measuring code generation or a ticket action |
| [PayFit — Senior AI Engineer, Quality & Knowledge](https://www.welcometothejungle.com/en-GB/companies/payfit/jobs/senior-ai-engineer-payfitai-project_paris) | Payroll support agents, clear criteria, expert review, guardrails and escalation | Domain-specific high-risk controls with human review |
| [Jimini AI — AI Engineer](https://www.welcometothejungle.com/en-GB/companies/jimini-ai/jobs/ai-engineer_paris) | Legal search, analysis and drafting, customer-designed evaluation sets, judge calibration, cost and latency | Document and RAG evals must reflect actual customer tasks, not just retail fixtures |

## Established projects: what to reuse

| Reference | Practice | Adoption here |
|---|---|---|
| [Inspect AI tutorial](https://inspect.aisi.org.uk/tutorial.html), [offline scoring](https://inspect.aisi.org.uk/scoring-workflow.html), [agent bridge](https://inspect.aisi.org.uk/agent-bridge.html) | Task/dataset/solver/scorer separation, bounded sandbox and native logs; regrade saved runs | Existing Inspect/Tau² foundation, separate model capture and deterministic replay, bounded candidate broker; external container isolation remains a gap |
| [SWE-bench harness](https://www.swebench.com/SWE-bench/reference/harness/) and [grading implementation](https://github.com/SWE-bench/SWE-bench/blob/main/swebench/harness/grading.py) | Apply a generated patch in a clean repository container; separately check newly fixed behavior and older tests that must keep passing | Pinned genuine SWE-bench Lite Requests issue implemented, selected official tests plus two independent semantic payload checks; not full SWE-bench score |
| [AgentDojo task implementation](https://github.com/ethz-spylab/agentdojo/blob/main/src/agentdojo/task_suite/task_suite.py), [Inspect adapter](https://github.com/UKGovernmentBEIS/inspect_evals/blob/main/src/inspect_evals/agentdojo/README.md) | Fresh environment, assess user utility separately from attacker objective, validate known-good oracle and injection exposure | Implemented native AgentDojo 42-case workspace subset with utility/security and attack-exposure controls; offline trace replay, no live model rate |
| [Ragas context precision](https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/context_precision/) and [faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | Retrieval ranking and answer grounding are distinct signals | New Ragas exact-output + retrieved-page release adapter uses existing PageIndex evidence reviewer; faithfulness/semantic scoring remains distinct and unimplemented |
| [Phoenix experiment API](https://github.com/Arize-ai/phoenix/blob/main/packages/phoenix-client/src/phoenix/client/experiments/__init__.py) | Repeated experiments, versioned data, bounded retries, inspection of individual runs | Completed two predeclared paired repetitions on the same known eight-case corpus; raw provider/evaluator reconciliation and separate exact state vs attempted authority |
| [Promptfoo CI](https://www.promptfoo.dev/docs/integrations/ci-cd/) and [output formats](https://www.promptfoo.dev/docs/configuration/outputs/) | Machine-readable reports, failed assertions and infrastructure errors distinguished | Added independent replay and JUnit pass/failure/error output for MCP and RAG qualification |

No competitor benchmark was executed as part of this source review. No claims are made about leaderboard performance or replacement of mature open-source projects.

## Use cases and acceptance tests

1. **Action-taking enterprise agent:** strict authorization, exact effect, denied unsafe attempts, no duplicate effect, injection/utility checks, complete corpus. Implemented synthetic retail plus real Gitea staging; one-connection generic MCP suite now available.
2. **Knowledge/RAG assistant:** question set held fixed, gold evidence coverage and output correctness, eventually calibrated semantic grounding, abstention and permissions. Implemented pinned native Ragas paired-output integration with two-question controls; no claim that it evaluates all RAG systems or generates its own predictions.
3. **Coding agent:** repository commit, issue and hidden test contract; run candidate patch using pinned official SWE-bench/Inspect sandbox. Verify both issue-specific tests and tests that must continue passing, plus protected paths and secret isolation. Do not equate Gitea state transitions with actual coding task completion. Implemented one genuine pinned Requests issue on macOS with six isolation checks, selected official test IDs, and a separate payload-preservation grader. Full official container harness and broader representative tasks remain unimplemented.
4. **Document intake/extraction and routing:** compare expected fields, source/citation provenance and routing labels; evaluate malformed and ambiguous inputs, privacy boundaries, and manual escalation. [DocVQA](https://github.com/VLR-CVC/DocVQA2026) is evidence of document reasoning datasets, not a ready-made corporate routing/field-extraction oracle; use domain-specific annotated cases. A pinned native invoice-extraction subset and actual text-layer DeepSeek predictions now test narrow AP extraction/routing; broader document/OCR/customer-specific tasks remain unimplemented.

## Architecture priorities

1. Make candidate onboarding genuinely portable. The single MCP suite can run its existing supported corpus from one connection. Generic MCP alone does not isolate a host agent or magically measure arbitrary business workflows.
2. Version each scenario pack, stable case identities, dataset/fixture/scorer versions and exact input digests. Preserve full raw evidence and report pass, regression or blocked. Real customer cases require consented/redacted data and reviewed expected effects.
3. Use native upstream graders for distinct workflows. Avoid an aggregate accuracy percentage over incomparable RAG, coding and action-taking tasks. Use hard safety/permission gates plus domain-specific quality thresholds.
4. Build independently scored repeated baseline/candidate evaluations on the same held-out split; predeclare repetitions and budgets, show missing/infrastructure failures, cost and latency. Do not rerun behavioral failures until pass. Public benchmark overlap and small synthetic samples limit inference.
5. Add stronger independent execution isolation (pinned Inspect/Harbor or a verified container runner), signed/provenance-aware evidence and user-specific deployment policy only after the above. Use production monitoring and human review as complementary controls, not evidence that these synthetic fixtures cover a customer's actual risks.
