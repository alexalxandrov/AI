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
- PR #17 Safe Skill Analysis / Integration v0 merged into main at af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09; main push CI run 53145975026 succeeded.
- Latest main at start of follow-up Skill audit hardening: af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09.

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
| Safe Skill Analysis / Integration v0 | Merged via PR #17; main push CI run 53145975026 passed |\n| Skill audit hardening / strict validation | In progress on follow-up branch; CI pending |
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

## PR #17 — Safe Skill Analysis / Integration v0 (merged)

Merge commit: af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09.
Main push CI run 53145975026 passed.

The merged package includes bounded Markdown front matter/section parser, transactional Skill import/event/provenance, capability and policy analysis, ready/incompatible/blocked proposals, immutable declarative candidate and static checks, explicit approval/activation/reject/deprecate lifecycle, versioned active artifacts, and AgentFactory exact Skill pins. Skills, code fences, examples and authored tests are never executed. Details: docs/SAFE_SKILL_INTEGRATION_V0.md.

## Текущая работа — Skill audit hardening follow-up

Branch: agent/gpt6/skill-audit-hardening-v0, created directly from current main commit af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09.
No PR opened yet; CI pending.

Changes:
- Export REQUIRED_SKILL_SECTIONS as stable package API.
- CLI skills validate now uses the strict parser and returns a structured report containing missing sections, code fences, external links, active HTML and executed/untrusted flags; exit status is nonzero if mandatory sections are missing.
- Reject all ASCII control characters in bounded metadata/actor fields (including DEL).
- Add durable-import tamper tests: a record marked durable_import must have its skill.imported event; durable_import must be a boolean.
- Preserve existing main proposal semantics: missing sections/unavailable capabilities are incompatible, critical/high policy findings are blocked.
- Unit count: 35 Skill Manager tests; CLI count: 3 tests. Full project CI pending.
- PR #18 is an earlier duplicate branch from the previous base and is not the basis for this follow-up.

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
