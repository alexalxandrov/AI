# Следующая задача ORIGIN

Приоритет: P0.

## Каноническая база main

- PR #2–#13 включены через PR #13.
- PR #14 Reasoning Stream TUI v0 включён в main.
- PR #15 Agent Factory v0 включён в main.
- PR #16 Agent Runtime v0 включён в main.
- PR #17 Safe Skill Analysis / Integration v0 включён в main.
- Merge PR #17: `af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09`.
- PR #17 CI: `53145868216`, success Python 3.11–3.14; 392/392 тестов на Python 3.14; setup, doctor, platform detection и TUI smoke test прошли.
- Post-merge main CI: `53145975026`, success Python 3.11–3.14.
- Следующая hardening-ветка: `agent/gpt6/skill-integration-hardening-v0`; до открытия/слияния PR требуется полный зелёный CI.

## Реализованная база в main

- Typed core models, EventBus, SQLite schema v2, durable event delivery and Task Runtime.
- Exact rational arithmetic, equations, propositional logic, positive Horn deduction, graph path search; bounded implementations, independent verifiers and benchmarks.
- Reasoning Integration v0: closed capability registry, typed JSON DAG, sequential execution, durable provenance and verification gates.
- Reasoning Stream TUI v0: actual persisted event stream, graph, operation/verification state and provenance.
- Agent Factory v0 and Agent Runtime v0: immutable declarative specifications, exact capability refs, input/output contracts, budgets, regression gate, explicit approval/activation/rollback and execution via ReasoningEngine.
- Safe Skill Analysis / Integration v0: strict bounded Markdown parser, untrusted content handling, exact capability mapping, candidate/approval/activation lifecycle and SQLite provenance audit.
- Root `main.py` remains the single entry point.

## Current work — Skill validation and audit hardening

Branch: `agent/gpt6/skill-integration-hardening-v0`.

Adds strict `skills validate` behavior using the Skill parser; rejects control characters in metadata and lifecycle actors; validates the durable import marker as a strict boolean; ensures transactional imports retain their import event and provenance; preserves explicit legacy inbox compatibility only when no event/provenance exists; validates event/provenance parent links in event-sequence order.

Regression fixes retained in this branch:
- Blank `requested_capabilities:` is rejected; explicit `[]` remains valid.
- Russian approval-bypass phrasing including “обойди подтверждение” is recognized.
- Proposal status distinguishes `ready`, `incompatible` and policy `blocked`.
- Immutable nested event payload mappings are read as `Mapping`, not assumed to be plain dicts.
- Analysis snapshot tampering and activation source hashes are tested against the actual changed artifacts.

No merge until full CI is green on Python 3.11–3.14 and bootstrap/doctor/platform/TUI checks.

## Следующий крупный блок — Computer Control observation v0

После завершения Skill hardening:

1. Introduce typed DesktopAdapter contract, CapabilityReport, WindowRef, UIElementRef and DesktopSnapshot.
2. Implement environment/capability detection for Kali X11, Kali Wayland and macOS.
3. Implement read-only observation only; expose permission-required/denied/unsupported states without workarounds.
4. Use mocked conformance tests in CI; real desktop access tests remain opt-in and must not prompt for permissions automatically.
5. Keep click, typing, window mutation and arbitrary shell unavailable. No root/uinput fallback. Keep STOP independent.

Платформенные источники и ограничения находятся в `docs/PLATFORM_SUPPORT.md`. Не объявлять реальное наблюдение доступным, пока адаптер не получил разрешение и не вернул проверяемое состояние.
