# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: `main`.

## Каноническая история

- PR #2–#13 включены в main итоговым merge PR #13.
- Merge commit: `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.
- Предшествующий head reasoning integration: `423d34ed2a0efb48c72f4f311c625189de02493fbde7c57b9d5614b62e9d469a`.
- Main push CI run `53136891587`: success.
- PR #13 CI run `53119577771`: success on Python 3.11–3.14; 310/310 tests on Python 3.14; setup, doctor, platform detection and TUI smoke test passed.
- PR #2 распознан GitHub как merged; PR #3–#12 закрыты как superseded после включения их commit history в main. Не считать их незлитыми изменениями.

## Назначение и ограничения

Локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

- Готовые LLM, чужие веса, дистилляция, скрытые вызовы моделей и fallback запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические, поисковые методы, собственные нейросетевые архитектуры и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой `main.py` — постоянная единая точка запуска.
- Markdown Skills — недоверенные декларативные документы, не исполняются напрямую.
- Computer Control выключен по умолчанию; нужны нативные permissions, Policy Gate, postcondition checks и независимый STOP.

## Среды

Цели Computer Control первой линейки: Kali Linux / X11, Kali Linux / Wayland и macOS; Windows не входит в первую линейку.
На машине пользователя ранее read-only detection подтвердила Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10. Никакие пакеты или системные настройки этим обнаружением не менялись.

## Реализовано в main

- `main.py`: setup, doctor, platform detection, русский TUI, Markdown Skill import/validate/list, reasoning CLI.
- `origin/core/models.py`: immutable typed task, graph, operation, verification, provenance and event records.
- `origin/core/events.py`: bounded in-process EventBus и SQLite-backed DurableEventBus.
- `origin/core/storage.py`: SQLiteStore, schema v2, migrations, transactional writes, DAG/provenance relations, append-only records, durable delivery ledger.
- `origin/core/task_runtime.py`: task lifecycle, atomic transitions, graph persistence, child retry policy, durable trace.
- `origin/math/rational.py`, `parser.py`: собственная точная рациональная арифметика и bounded parser.
- `origin/math/equations.py`: линейные уравнения одной переменной с независимой подстановочной проверкой.
- `origin/math/logic.py`: bounded propositional parser/AST, exhaustive truth table, SAT/UNSAT, tautology/contradiction.
- `origin/math/deduction.py`: bounded positive Horn forward chaining, derivation provenance и независимая проверка fixed point.
- `origin/math/graph.py`: BFS/Dijkstra, deterministic tie-breaking и независимая проверка оптимальности.
- `origin/core/reasoning.py`: closed registry пяти capabilities, typed JSON DAG, deterministic IDs, sequential executor, explicit references, verification gates, SQLite operations/verifications/provenance/events.
- Versioned benchmarks для математических, логических, дедуктивных, графовых и end-to-end reasoning components.
- Компьютерное управление остаётся не реализованным и выключенным.

## Статус компонентов

| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented; CI и ранее локальный smoke |
| Markdown Skill intake | Implemented; pending_review only |
| Runtime platform detection | Implemented; read-only проверка Kali/XFCE/X11 |
| Typed core models / EventBus / SQLite schema v2 | Implemented; CI passed |
| Task Runtime v0 | Implemented; CI passed 109 tests |
| Exact math / expression parser | Implemented; CI passed 153 tests |
| Simple equations v0 | Implemented; CI passed 202 tests |
| Propositional logic v0 | Implemented; CI passed 240 tests |
| Explicit Horn deduction v0 | Implemented; CI passed 281 tests |
| Graph path search v0 | Implemented; CI passed 301 tests |
| Reasoning integration v0 | Merged to main; CI passed 310 tests |
| Reasoning Stream TUI v0 | Implemented on PR #14 branch; CI run 53138172723 passed on Python 3.11–3.14, 321/321 tests on Python 3.14; not yet merged to main |
| Agent Factory v0 | Planned PR #15 |
| Kali X11 / Wayland / macOS Computer Control adapters | Planned PR #17 |

## Текущая работа

PR #14 — Reasoning Stream TUI v0.
Branch: `agent/gpt6/reasoning-stream-tui-v0`.
Base at creation: main merge commit `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`.

Цель реализована и проверена CI: компактный русский renderer реальных durable events; live sequence/time, capability/version, input/result hashes, operation/verification status, DAG dependencies, blocked branches and opt-in provenance. Non-TTY plain text, safe truncation, terminal control sanitization and broken-pipe tolerance. No chain-of-thought simulation and no Computer Control. PR #14 remains open and unmerged; изменения не входят в main.

## CI

- Main merge push run `53136891587`: success.
- PR #13 final matrix run `53119577771`: success, Python 3.11–3.14, 310 tests on Python 3.14.
- Graph Path Search PR #12: runs `53118460200` and `53118461742`, success, 301 tests.
- Explicit Rule Deduction PR #11: runs `53051445689`, `53051450896`, `53051452027`, success, 281 tests.
- Propositional Logic PR #10: runs `53050169289`, `53050187258`, success, 240 tests.
- Simple Equations PR #9: run `53048705246`, success, 202 tests.
- Mathematical baseline PR #8: run `53047650522`, success, 153 tests.
- Task Runtime PR #7: run `53046959025`, success, 109 tests.
- Durable EventBus PR #6: run `53031337965`, success on Python 3.11–3.14.
- Earlier infrastructure PR runs are recorded in WORK_LOG.md.

## Следующие этапы

1. Finish and validate PR #14 Reasoning Stream TUI v0.
2. PR #15 Agent Factory v0: typed agent/skill specs, isolated candidate workspace, static checks, unit tests, benchmark regression, explicit approval, rollback.
3. PR #16 safe Skill analysis/integration pipeline only if not covered by Agent Factory.
4. PR #17 capability reporting and read-only observation adapters for Kali X11, Kali Wayland and macOS.
5. Later: policy-gated click/type with postcondition verification and independent STOP.
6. Own neural architecture experiments only after symbolic baselines show measurable limits.

## Межагентная передача

Repository is source of truth. Start by reading AGENTS.md, HANDOFF.md, docs/DECISIONS.md, docs/PROJECT_STATE.md, docs/NEXT_TASK.md and docs/WORK_LOG.md. Verify actual remote refs. New work normally starts from current main in a separate branch and goes through PR. Never call unmerged work part of main. Record exact commits, CI run IDs, tests and remaining limits.
