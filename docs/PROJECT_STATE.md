# Состояние проекта ORIGIN

Дата: 2027-01-01.
Репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.

## Каноническая история main

- PR #2–#13 включены в main через PR #13.
- PR #14 Reasoning Stream TUI v0 включён в main; merge commit a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323.
- PR #15 Agent Factory v0 включён в main; merge commit db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095.
- PR #16 Agent Runtime v0 включён в main; merge commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
- PR #15 final validation run 53140792703: success Python 3.11–3.14; 344 tests on Python 3.14.
- PR #16 final validation run 53142459152: success Python 3.11–3.14; 356 tests on Python 3.14.
- Main push runs after PR #16: 53142537819 and 53142576958, both success Python 3.11–3.14; run 53142537819 reports 356/356 tests on Python 3.14.
- Latest main at start of PR #17: ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.

## Назначение и ограничения

ORIGIN — локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

- Готовые LLM, чужие веса, distillation, hidden model APIs and fallback запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические и поисковые методы, собственные neural architectures и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой main.py — единая точка запуска.
- Markdown Skills — недоверенные декларативные документы, не исполняются напрямую.
- Computer Control выключен по умолчанию; нужны native permissions, Policy Gate, postcondition checks и независимый STOP.

## Целевые платформы

Первая линейка Computer Control: Kali Linux/X11, Kali Linux/Wayland и macOS; Windows пока не включён. Ранее read-only detection на основной машине подтвердила Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10; системные пакеты и настройки ОС не менялись.

## Реализовано в main

- Root main.py: bootstrap setup, doctor, platform detection, Russian TUI, Skill inbox import/validate/list, Agent Factory/Runtime CLI and reasoning CLI.
- Typed core models, in-process EventBus, SQLite schema v2, durable event delivery and Task Runtime.
- Exact math, equations, propositional logic, explicit Horn deduction and graph search with bounded implementations, independent verifiers and benchmarks.
- Reasoning Integration v0: closed registry of five capabilities, typed JSON DAG, sequential execution, explicit references, independent verification gates and durable records.
- Reasoning Stream TUI v0: Russian durable event stream, DAG, operation/verification states, provenance view, non-TTY fallback and terminal sanitization.
- Agent Factory v0: immutable declarative candidates, exact capability/Skill refs, contracts/budgets, six fixed regression suites, explicit approval/activation/rollback and durable candidate provenance/events.
- Agent Runtime v0: active Agent Spec execution through ReasoningEngine, output binding/contracts, output VerificationRecord, provenance, event journal, deterministic idempotency and CLI execution.
- Computer Control remains unimplemented and disabled.

## Статус компонентов

| Компонент | Статус |
|---|---|
| Bootstrap / root launcher | Implemented; main CI passed |
| Markdown Skill inbox import | Implemented; pending_review only before Safe Skill pipeline |
| Runtime platform detection | Implemented; read-only Kali/XFCE/X11 detection verified |
| Typed core / EventBus / SQLite v2 | Implemented; CI passed |
| Task Runtime v0 | Implemented; CI passed |
| Exact math / equations / propositional logic / Horn deduction / graph search | Implemented; independent verification and CI passed |
| Reasoning Integration v0 | Merged to main; CI passed |
| Reasoning Stream TUI v0 | Merged to main; CI passed |
| Agent Factory v0 | Merged via PR #15; final CI 344 tests |
| Agent Runtime v0 | Merged via PR #16; final CI 356 tests |
| Safe Skill Analysis / Integration v0 | In progress on PR #17 branch; full CI pending |
| Kali X11 / Wayland / macOS Computer Control adapters | Planned PR #18 |

## PR #15 — Agent Factory v0

Branch: agent/gpt6/agent-factory-v0-main.
Merge commit: db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095.
Final PR validation run 53140792703 passed Python 3.11–3.14 with 344 tests on Python 3.14.
Details: docs/AGENT_FACTORY_V0.md.

## PR #16 — Agent Runtime v0

Branch: agent/gpt6/agent-runtime-v0.
Merge commit: ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
PR CI run 53142459152 passed Python 3.11–3.14 with 356 tests on Python 3.14. Main push CI runs 53142537819 and 53142576958 passed.
Details: docs/AGENT_RUNTIME_V0.md.

## Текущая работа — PR #17 Safe Skill Analysis / Integration v0

Branch: agent/gpt6/skill-integration-v0, based directly on latest main commit ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98.
PR #17 has not yet been opened; CI has not yet been run for this branch.

Implemented so far:
- New origin.skills package with a bounded front-matter and heading parser.
- Skill import is transactional across inbox bytes, registry, SQLite EventRecord and IMPORTED_KNOWLEDGE ProvenanceRecord; bounded deterministic identifiers support maximum-length valid id/version pairs.
- Analysis snapshots, Integration Proposals, candidate files and test reports have hash/identity checks at later lifecycle boundaries. Registry status/transitions are checked against exact append-only SQLite events and provenance lineage; legacy untouched pending_review entries remain supported.
- Optional language/compatibility and JSON requested_capabilities metadata; multiple versions of the same ID coexist, duplicate id/version pair rejected.
- Required section analysis, capability ID/version mapping and policy-conflict detector.
- Reports unsupported capability requests, missing required sections, external links and active HTML includes without fetching or executing them.
- Declarative Integration Proposal with ready/incompatible/blocked outcomes.
- Immutable declarative candidate JSON; no Python or other executable candidate is created.
- Static candidate tests verify analysis/proposal/source/candidate hashes, project-root containment, non-executable markers and current capability versions; proposal/candidate/report snapshots are revalidated at approval/activation; Skill-authored Examples/Tests are not run.
- Explicit approve/activate/deprecate/reject lifecycle with version-specific active copies and SQLite EventRecord/ProvenanceRecord.
- AgentFactory updated to resolve Skill refs by exact ID+version+SHA-256 when several versions are registered.
- main.py CLI: skills import/list/validate/analyze/propose/build-candidate/test/approve/activate/reject/deprecate/show.
- Tests added for parser, lifecycle, English/Russian policy findings, compatibility, source/analysis/proposal/candidate/report hashes, capability drift, symlinks, version coexistence, durable import/registry consistency, rollback on journal failure, max-length identifiers and CLI.

Current limitations:
- Policy scan is a deterministic lexical detector, not a general-purpose semantic/prompt-injection classifier.
- External links are only reported; never fetched.
- Skill body is not automatically injected into Agent Runtime or interpreted by ReasoningEngine. It becomes a versioned reference artifact linked to allowed capabilities.
- Candidate has no executable code; tests from Markdown are not executed.
- Single writer process per project DB; no cross-process leases.

## CI history

- Main after PR #16: run 53142537819 success, Python 3.11–3.14; 356/356 tests on Python 3.14. Run 53142576958 also success.
- PR #16: run 53142459152 success, Python 3.11–3.14; 356 tests.
- PR #15: run 53140792703 success, Python 3.11–3.14; 344 tests.
- PR #14: run 53138264567 success, Python 3.11–3.14; 321 tests.
- PR #13: run 53119577771 success, Python 3.11–3.14; 310 tests.
- Earlier component CI history is in docs/WORK_LOG.md.

## Следующие этапы

1. Complete and validate Safe Skill Analysis / Integration v0 (PR #17).
2. PR #18: capability reporting and read-only observation adapters for Kali X11, Kali Wayland and macOS.
3. Later: policy-gated click/type actions with postcondition verification and independent STOP.
4. Own neural architecture experiments only after symbolic benchmarks identify measurable limits.

## Межагентная передача

Repository is the source of truth. Read AGENTS.md, HANDOFF.md, docs/DECISIONS.md, docs/PROJECT_STATE.md, docs/NEXT_TASK.md and docs/WORK_LOG.md. Verify actual remote refs, PR base/head and CI. New work normally starts from current main; stacked work is allowed only when explicitly documented. Never call unmerged changes part of main. Record exact commits, CI run IDs, test totals and limitations.
