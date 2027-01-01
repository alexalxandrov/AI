# Следующая задача ORIGIN

Приоритет: P0.

## Каноническая база main

- PR #2–#13 включены через PR #13.
- PR #14 Reasoning Stream TUI v0 включён в main.
- PR #15 Agent Factory v0 включён в main; merge commit db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095.
- PR #16 Agent Runtime v0 включён в main; merge commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
- Main push runs 53142537819 and 53142576958: success Python 3.11–3.14; run 53142537819 confirms 356/356 tests on Python 3.14.

## Реализованная база в main

- Typed core models, EventBus, SQLite schema v2, durable event delivery and Task Runtime.
- Exact math, equations, propositional logic, explicit Horn deduction and graph search with bounded implementations, independent verifiers and benchmarks.
- Reasoning Integration v0: closed capability registry, typed JSON DAG, sequential execution and durable provenance.
- Reasoning Stream TUI v0: actual durable event stream, graph, operation/verification status and provenance.
- Agent Factory v0: immutable declarative agent candidates, exact capability/Skill refs, input/output contracts, budgets, regression gate, explicit approval/activation/rollback.
- Agent Runtime v0: execute active Agent Specs through ReasoningEngine, output bindings/contracts, final verification/provenance/event, deterministic idempotency and main.py agents execute.
- Root main.py remains the project entrypoint.

## PR #17 — Safe Skill Analysis / Integration v0 (current work)

Branch: agent/gpt6/skill-integration-v0, created from current main commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
PR #17 has not yet been opened. CI pending.

### Implemented so far

- New origin.skills package and SkillManager.
- Strict bounded Markdown front matter and level-two section parser.
- Metadata: id/name/version/description, optional language/compatibility and JSON array requested_capabilities.
- Skill identity is (id, version, SHA-256); different versions of the same ID coexist.
- Required sections: Purpose, Scope, Inputs, Outputs, Preconditions, Knowledge / Rules, Procedure, Verification, Constraints, Examples, Tests and Provenance requirements.
- Analysis checks source integrity/path, exact requested capability IDs and versions, required section coverage, code fences, external links and active HTML.
- Static policy scan for instruction override, safety disablement, approval bypass, privilege escalation, shell execution, secret exfiltration, download/execute, protected-core mutation, pretrained model requirements, remote shell pipelines and active HTML includes.
- External links are report-only; no network access.
- Proposal state: ready / incompatible / blocked.
- Candidate is immutable declarative JSON only; no code generation or execution.
- Static test suite checks file hashes, candidate/proposal identity, source containment, non-executable flags and live capability versions. Markdown code/tests are never run.
- Approval and activation require explicit actor; active source stored per ID/version and exact hash; deprecate/reject transitions durable.
- Lifecycle transitions use SQLite EventRecord and ProvenanceRecord; registry state is compensated if event journaling fails.
- AgentFactory reference checker now supports several Skill versions under the same ID and pins exact id+version+SHA-256.
- Import itself writes a durable skill.imported event plus IMPORTED_KNOWLEDGE provenance transactionally with inbox bytes and registry record.
- Deterministic bounded IDs keep provenance/correlation records valid even for max-length Skill id/version.
- Analysis, Proposal, Candidate and static-test report hashes are cross-checked at proposal/build/test/approval/activation boundaries; registry status/transitions must match SQLite event/provenance journal.
- CLI validate uses the strict parser and reports missing mandatory sections without executing content.
- main.py CLI: import/list/validate/analyze/propose/build-candidate/test/approve/activate/reject/deprecate/show.

### PR #17 acceptance criteria

1. Strict parser rejects malformed/duplicate/unknown front matter, malformed capability arrays, duplicate section headings, excessive metadata and unclosed code fences.
2. UTF-8, file size, root containment and symlink restrictions are enforced.
3. Source hash must match imported registry at analysis, proposal, candidate test and activation boundaries.
4. Capability map contains only exact existing ID/version pairs; unsupported requests become incompatible and never trigger substitution or permission grants.
5. All required sections must be present and non-empty for candidate readiness.
6. Static policy findings identify rule ID, severity and bounded excerpt; critical/high conflicts block candidate creation.
7. HTML includes and external links are not loaded; links are listed for manual review.
8. Proposal records analysis hash, capability mapping, missing requirements, policy findings and human decisions.
9. Candidate is immutable JSON with executable=false; no code generation, dynamic import or execution.
10. Static tests verify source/candidate/proposal hashes, contained paths and current pinned capability versions; Skill-authored Examples and Tests are never executed.
11. Human approval is required before activation; actor/note are recorded.
12. Activation copies exact bytes into a versioned directory and writes an immutable active manifest.
13. Multiple versions of one Skill ID coexist; AgentFactory resolves the exact version/hash.
14. Import and lifecycle EventRecord/ProvenanceRecord are durable and linked; inbox/registry/active artifacts are compensated when journal writes fail; registry state must match the SQLite journal.
15. CLI end-to-end path works: import → analyze → propose → build-candidate → test → approve → activate.
16. Rejection/deprecation are valid guarded transitions.
17. CI must pass Python 3.11–3.14, complete unit suite, setup, doctor, platform detection and TUI smoke.
18. Import/analysis/proposal/candidate/test/approval/activation must reject altered source, analysis snapshot, proposal, candidate, test report or registry lifecycle history.
19. Same Skill ID with multiple versions must coexist; duplicate id/version import is rejected and ambiguous lookups require explicit version.

### Known boundaries to retain

- Lexical policy scan is deterministic and bounded; it is not a universal prompt-injection or natural-language classifier.
- External links remain unfetched; no remote imports.
- Skill text is not automatically fed into ReasoningEngine/Agent Runtime. Active Skill is a pinned declarative reference; a future bounded adapter must define its use.
- No executable artifacts are built from Markdown. No shell, subprocess, LLM, weights, network actions or Computer Control.
- Single writer process per project DB; no cross-process locks/leases.

## Следующая задача после PR #17: PR #18 — Capability Reporting and Read-only Computer Control

- Build capability availability reports with platform-specific status and exact permission requirements.
- Read-only adapters for Kali X11, Kali Wayland and macOS.
- No click/type actions in PR #18. No root, uinput or permission bypass. Use native supported APIs/portals and honest capability reports.
- STOP remains independent of reasoning.

## Later

- Policy-gated click/type with confirmation and postcondition verification.
- Independent STOP mechanism for Computer Control.
- Own neural architecture experiments only after symbolic baselines show measurable limitations.

## Hard restrictions

- No ready-made LLM, pretrained/imported weights, distillation, hidden model APIs, fallback or imitation learning.
- No Gradient Descent or corpus training.
- No code from Skill or Agent specs is executed.
- No shell/subprocess, root/system permission escalation or permission bypass.
- No fabricated chain-of-thought; show actual events, operations, evidence and verification.
- Russian is primary user-facing language.
- STOP remains independent of reasoning/runtime.

## Agent handoff

Read AGENTS.md, HANDOFF.md, docs/PROJECT_STATE.md, docs/DECISIONS.md, this file and docs/WORK_LOG.md. Verify current main/branch/PR/base/head and CI. New work should start from latest main in its own branch unless stacked ancestry is explicitly documented. Never call unmerged work part of main. Do not merge without user authorization.
