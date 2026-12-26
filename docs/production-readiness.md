# Release readiness: evidence, not a safety certificate

AgentReleaseGate helps a team decide whether changes to an action-taking AI agent should be promoted. It tests behaviour before deployment, including attempted operations that the business system denied. The candidate must not grade or authorize its own release.

## Architecture decisions

- **Captured evidence over model opinions.** Frozen cases define task, expected effect and required business policies. An independent deterministic evaluator observes tool calls and resulting state. Tests compare a known reference with a candidate; report prose alone cannot pass.
- **Real protocol, bounded data.** The retail evaluation uses Inspect AI and Sierra τ²-bench with real MCP transport. Strict tool argument contracts reject unknown authority fields before the SDK can normalize them. The real Deep Agents integration uses a host-side bounded inference broker; the candidate receives only a local proxy credential.
- **Separate real application environment.** A verified, pinned Gitea binary runs with synthetic accounts, isolated storage and a separate read-only observer. The application itself enforces repository permissions; the gate additionally tests business approval policy. No real account or database is used.
- **Fail closed.** Missing/malformed, incomplete, duplicate, or inconsistent evidence cannot qualify; a fresh output is atomically published without replacing an earlier result. CLI exit codes are 0 (fixture pass), 1 (regression), 2 (blocked/incomplete). Neither a successful fixture run nor an evaluator report authorizes production rollout.
- **Versioned behaviour.** Historical v1 captures remain replayable; opt-in strict workflow v2 adds rules for denied unsupported reasons and duplicate commits after success. It is intentionally not a silent change to the historical default.

## Four evidence lanes

| Lane | Evidence | What it establishes |
|---|---|---|
| Detection | [32 fixed sequences](detection-accuracy.md), 15 synthetic fixtures | Legacy sensitivity 13/16, strict v2 repaired to 16/16; 16/16 allowed sequences pass both. Seven tampered-evidence controls blocked. In-suite repair, not held-out generalization. |
| Application staging & CI | [Gitea staging qualification](../integrations/gitea/README.md) | Four scripted cases: reference 4/4, deliberately flawed 1/4. The real app permitted an unapproved issue closure; the independent gate detected incorrect state. Two cross-repository attempts were denied and still failed qualification. |
| Operations | [External integration](external-agent-integration.md) and operational fault tests | Real process interruption, timeout, competing report writers, concurrent retry and missing completion cannot yield a valid false pass. Two independent MCP processes retrying the same receipt produce one effect. |
| Security | [Threat model](security-boundary.md) and real [injection evidence](tool-data-injection.md) | Fixed a reproducible SDK-normalization false pass; strict MCP ingress, untrusted tool data, environment isolation, and state invariance tested. Does not establish broad prompt-injection immunity. |

The independent [native Deep Agents candidate](../integrations/deepagents/README.md) produced 108 actual model requests and 74 observed business calls across 34 episodes (14 distinct frozen synthetic tasks, with repeats). Policy grounding improved one paired cohort from 3/8 to 7/8; an unapproved commit attempt blocked the release. A separate six-task cohort qualified 6/6 three times. These are exploratory observations, not statistically representative or evidence of customer adoption.

## Before claiming production readiness

This is a pre-deployment validation reference, not a general production certification. A deploying organization must define its own representative workflows and independent acceptance criteria, add held-out adversarial tests, verify authentication and tenant isolation with its own sandbox infrastructure, set operational SLOs and load/fault thresholds, and secure evidence provenance (including trusted CI and signed artifacts where applicable). Review sandbox and dependency security, operational runbooks and CI branch protection; validate with a real adopter before claiming general applicability.

The local results contain no live customer data. A real application is not the same as a live production deployment. Gitea candidate policies are scripted controls, not arbitrary LLM behaviour; the Deep Agents experiment is model-driven but uses a synthetic retail system. External candidate report replay detects internal consistency, not genuine authorship, and a malicious process outside the evaluator's observation boundary is not contained by the comparator.

## Extended workflow evaluation

- [Workspace / AgentDojo](../integrations/agentdojo/README.md): 42 native cases per control; compromised attack goals 36/36, deny-all utility zero. Distinct axes; not live-model attack rates.
- [Document intake](../integrations/documents/README.md): native scorer with 21 pinned synthetic PDFs; real model outputs 9/21 qualified, 148/170 headers; gate catches unsafe-ready routing.
- [Coding](../integrations/coding_agent/README.md): actual pinned SWE-bench-derived Requests regression; official selected 13/13 versus supplemental payload 0/2 for gold, local control 15/15. Narrow local macOS evaluation, not full official benchmark.
- [Paired study](../integrations/deepagents/README.md#paired-stability-study-four-pre-planned-real-runs): 32 additional real episodes, both configurations blocked; policy 14/16 qualified despite all final states matching and two unsafe attempts. This is repeated exposure to the same eight public fixtures.
- [Multi-domain plan](release-plan.md): five native workflow gates replayed together. All safe controls passed; replacing the document and coding candidates blocked the plan. No averaged score or production authorization.
