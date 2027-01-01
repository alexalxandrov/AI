# Следующая задача ORIGIN

Приоритет: P0.

## Каноническая база main

- PR #2–#13 включены через PR #13.
- PR #14 Reasoning Stream TUI v0 включён в main.
- PR #15 Agent Factory v0 включён в main; merge commit db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095.
- PR #16 Agent Runtime v0 включён в main; merge commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
- PR #17 Safe Skill Analysis / Integration v0 merged to main at af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09; main push CI run 53145975026 passed.
- Main push runs 53142537819 and 53142576958: success Python 3.11–3.14; run 53142537819 confirms 356/356 tests on Python 3.14.

## Реализованная база в main

- Typed core models, EventBus, SQLite schema v2, durable event delivery and Task Runtime.
- Exact math, equations, propositional logic, explicit Horn deduction and graph search with bounded implementations, independent verifiers and benchmarks.
- Reasoning Integration v0: closed capability registry, typed JSON DAG, sequential execution and durable provenance.
- Reasoning Stream TUI v0: actual durable event stream, graph, operation/verification status and provenance.
- Agent Factory v0: immutable declarative agent candidates, exact capability/Skill refs, input/output contracts, budgets, regression gate, explicit approval/activation/rollback.
- Agent Runtime v0: execute active Agent Specs through ReasoningEngine, output bindings/contracts, final verification/provenance/event, deterministic idempotency and main.py agents execute.
- Root main.py remains the project entrypoint.

## PR #17 — Safe Skill Analysis / Integration v0 (merged)

Merged to main at af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09. Main push CI run 53145975026 succeeded. The merged subsystem includes transactional Skill import, strict parser, exact capability analysis, English/Russian policy findings, declarative integration proposals/candidates, static tests, explicit approval/activation/reject/deprecate, immutable versions and SQLite event/provenance audit.

## Current follow-up — PR #19 Skill audit hardening

Branch: agent/gpt6/skill-audit-hardening-v0, created from the latest main commit above. PR not yet open; CI pending.

Implemented deltas:
- Export REQUIRED_SKILL_SECTIONS as package API.
- Strict `main.py skills validate`: structured mandatory-section report, code fence/link/HTML reporting, untrusted/executed flags; exits nonzero on missing required sections.
- Reject DEL and all other ASCII control characters in Skill metadata/lifecycle actor fields.
- Add tests that durable_import=true cannot be used without an SQLite skill.imported event and that durable_import must be a boolean.
- Preserve main's nuanced proposal classification: missing sections/unsupported capabilities are incompatible; high/critical policy findings are blocked.
- Current Skill-specific test files: 35 unit tests and 3 CLI tests; run full CI before claiming validation.
- Earlier PR #18 branch is superseded; do not use its divergent base.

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
