# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01.
Канонический репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: main.
Текущая разработка ведётся последовательными ветками/PR поверх предыдущих. Незлитые ветки не считать частью main.

## Назначение
Локальная платформа независимого reasoning и создания специализированных агентов без готовых LLM и заимствованных весов.

## Утверждённые ограничения
- Готовые LLM, чужие веса, дистилляция и скрытые вызовы моделей запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические, поисковые методы, собственные нейросетевые архитектуры и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI белым по чёрному.
- Корневой main.py — постоянная единая точка запуска.
- Markdown Skills импортируются как недоверенные документы; напрямую не исполняются.
- Computer Control выключен по умолчанию; требуются Policy Gate, явные permissions, postcondition checks и STOP.

## Платформы и фактически проверенная среда
Охват Computer Control: Kali Linux / X11, Kali Linux / Wayland и macOS. Windows не входит в первую линейку.
На пользовательской машине подтверждены Kali GNU/Linux Rolling, XFCE, X11 и Python 3.14.10; read-only detection не меняло ОС.

## Реализовано в текущей последовательности веток
- main.py: bootstrap CLI/TUI, setup, doctor, импорт/список/проверка Markdown Skills.
- origin/core/models.py: семь frozen data classes в шести контрактах.
- origin/core/events.py: bounded FIFO in-process EventBus и DurableEventBus с SQLite-backed subscriptions/delivery ledger.
- origin/core/storage.py: SQLiteStore, schema version 2, migration ledger, transactional writes, graph/provenance foreign keys, append-only records, event journal and durable consumer-delivery ledger.
- origin/math/rational.py и parser.py: собственная точная рациональная арифметика и безопасный arithmetic parser; PR #8.
- origin/math/equations.py: решатель линейных уравнений одной переменной на Rational; PR #9.
- origin/math/logic.py: ограниченный parser/AST, полный truth-table evaluator, SAT/UNSAT classification; PR #10, CI passed 240/240.
- origin/math/logic_audit.py: независимый semantic evaluator поверх того же AST и связанные in-memory audit records.
- origin/math/deduction.py: bounded forward-chaining engine для typed positive Horn facts/rules; round-based, deterministic, range-restricted, set semantics; PR #11, CI passed 281/281.
- origin/math/deduction_audit.py: независимая проверка derivation steps, premise provenance и fixed-point closure; in-memory audit bundle.
- Базовые audit paths создают связанные OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord; PR #13 подключает их к SQLite/DurableEventBus через ReasoningEngine.
- origin/math/graph.py: typed immutable Graph/Edge, BFS для unweighted, Dijkstra для non-negative weighted, deterministic lexical tie-breaking; PR #12, CI passed 301/301.
- origin/math/graph_audit.py: edge certificate, exact cost and independent Bellman-Ford-style optimality verification; in-memory audit bundle.
- origin/core/reasoning.py: закрытый реестр пяти возможностей, строгий typed JSON DAG, deterministic IDs, последовательное исполнение, явные $ref зависимости, независимые verification gates, persisted operation/verification/provenance/event records.
- origin/core/reasoning_benchmark.py и benchmarks/reasoning-integration-v0/manifest.json: versioned end-to-end suite для всех пяти capabilities и передачи результата между узлами.
- main.py: команды reason/capabilities/trace и русская TUI-команда «выполнить» с потоковой печатью реальных событий по SQLite sequence.
- Публичные API моделей, EventBus, SQLiteStore и ReasoningEngine экспортируются через origin.core; математические API экспортируются через origin.math.
- Core использует только стандартную библиотеку Python; сторонних зависимостей не добавлено.
- Computer Control остаётся выключенным по умолчанию.

## Статус компонентов
| Компонент | Статус |
|---|---|
| Bootstrap и root launcher | Implemented; локально проверен |
| Базовый русский TUI | Implemented; smoke test пройден |
| Markdown Skill import/registry | Implemented; pending_review only; тесты пройдены |
| Read-only обнаружение Kali/XFCE/X11 | Implemented; проверено в среде пользователя |
| Typed core models | Implemented; 40 тестов пройдены в CI |
| In-process Event Bus | Implemented; 54 теста пройдены в CI |
| SQLite persistence | Schema v2 and durable delivery ledger implemented in PR #6; CI success on Python 3.11–3.14 |
| Durable EventBus integration | Implemented in PR #6; CI success |
| Task Runtime v0 | Implemented in PR #7; commit 6a846519054918c6cae5e563c64d28c2552aa6113a8287b2260c567b741e26c7 verified: 109/109 tests passed on Python 3.11–3.14 |
| Mathematical/Symbolic baseline | Rational and expression parser in PR #8; 153/153 tests passed on Python 3.11–3.14 |
| Simple Equations v0 | Implemented in PR #9; 202/202 tests passed in CI on Python 3.11–3.14 |
| Propositional Logic v0 | Implemented in PR #10; 240/240 tests passed in CI on Python 3.11–3.14 |
| Explicit Rule Deduction v0 | Implemented in PR #11; 281/281 tests passed in CI on Python 3.11–3.14 |
| Graph Path Search v0 | Implemented in PR #12; 301/301 tests passed in CI on Python 3.11–3.14 |
| Потоковая трассировка TUI | Basic real-event stream implemented in PR #13; richer DAG visualization planned for PR #14 |
| Agent Factory / Self-Improvement | Planned for PR #15; isolated candidate/approval/rollback lifecycle |
| Linux X11 / Wayland adapters, macOS adapter | Planned |

## CI
- Reasoning Integration PR #13: CI pending; do not mark tested until final Python 3.11–3.14 matrix and setup/doctor/platform/TUI smoke steps pass.
- Graph Path Search PR #12: push run 53118460200 and PR run 53118461742 — success on Python 3.11, 3.12, 3.13 and 3.14; 301/301 tests on Python 3.14 log; all four jobs passed setup, doctor, platform detection and TUI smoke test.
- Explicit Rule Deduction PR #11: push run 53051445689 and PR runs 53051450896 / 53051452027 — success on Python 3.11, 3.12, 3.13 and 3.14; 281/281 tests on the Python 3.14 log; every job passed setup, doctor, platform detection and TUI smoke test.
- Propositional Logic PR #10: push run 53050169289 and PR run 53050187258 — success on Python 3.11, 3.12, 3.13 and 3.14; 240/240 tests on the Python 3.14 log; all four jobs passed Unit tests, setup, doctor, platform detection and TUI smoke test.
- Simple Equations PR #9: run 53048705246 for final code commit a079a8f8c244e78ae26b82a06849e4667fa5d5d301c73afdf9bd74e9f9e53b16 — success on Python 3.11, 3.12, 3.13 and 3.14; 202/202 tests on Python 3.14 log, all setup/doctor/platform/TUI smoke steps passed.
- Mathematical/Symbolic Baseline PR #8: run 53047650522 for commit 6562e2f80f175bf09c2851e5a884c353ba430654fdd7fa0958f0aa31cd9703fd — success on Python 3.11, 3.12, 3.13 and 3.14; 153/153 tests on the Python 3.14 log, and Unit tests/setup/doctor/platform/TUI smoke steps passed in all four jobs.
- Task Runtime PR #7: GitHub Actions run 53046959025 for commit 6a846519054918c6cae5e563c64d28c2552aa6113a8287b2260c567b741e26c7 — success; 109/109 unit tests on Python 3.11, 3.12, 3.13 and 3.14. All four matrix jobs also passed setup, doctor, platform detection and TUI smoke test.
- Durable EventBus PR #6: GitHub Actions run 53031337965 — success on Python 3.11–3.14; all four matrix jobs passed Unit tests, setup, doctor, platform detection and TUI smoke test.
- PR #2: run 53027566625 — success на Python 3.11–3.14.
- Typed models: run 53028585938 — success на Python 3.11–3.14; 40 тестов.
- Event Bus: run 53029060686 — success на Python 3.11–3.14; 54 теста.
- SQLite persistence: run 53029744640 для commit 7f63547643f2ff628a6200403fc7470b265575cf6adfbe89a14627cd8e3bb72a — success на Python 3.11–3.14; 75/75 тестов подтверждены по Python 3.14 log, все четыре matrix jobs прошли.
- Во всех четырёх SQLite matrix jobs также прошли setup, doctor, platform и TUI smoke test.

## Последовательность интеграции
- PR #2–#12 образуют последовательную цепочку от main; PR #2–#12 остаются отдельными PR и не считаются частью main.
- PR #13: branch agent/gpt6/reasoning-integration-v0 строится поверх точного HEAD PR #12; CI pending.
- PR #7: https://github.com/alexalxandrov/AI/pull/7; строится поверх PR #6.
- PR #8: https://github.com/alexalxandrov/AI/pull/8; строится поверх PR #7.
- PR #9: https://github.com/alexalxandrov/AI/pull/9; строится поверх PR #8.
- PR #10: https://github.com/alexalxandrov/AI/pull/10; branch agent/gpt6/propositional-logic-v0 строится поверх HEAD PR #9.
- PR #11: https://github.com/alexalxandrov/AI/pull/11; branch agent/gpt6/explicit-rule-deduction-v0 строится поверх HEAD PR #10.
- Не считать изменения из цепочки частью main до фактического последовательного слияния.

## Новые решения пользователя (DEC-012–DEC-015)
- FAILED retry создаёт новую дочернюю задачу; родительская история неизменна.
- Task Runtime v0 работает последовательно; параллельное выполнение отложено до baseline.
- Отмена кооперативная на безопасной контрольной точке; emergency STOP независим.
- Первая baseline включает точную арифметику/рациональные числа, expression parsing, простые уравнения, propositional logic, explicit-rule deduction и graph path search.

## Следующий шаг
PR #13 Reasoning Integration v0 реализован в отдельной stacked branch; CI pending. Он связывает пять baseline capabilities через typed DAG, последовательный исполнитель, независимые проверки, durable SQLite provenance/events и русский поток реальных событий. После проверки PR #13 — PR #14 Reasoning Stream TUI v0 (более наглядное отображение DAG/ветвей/проверок), затем PR #15 Agent Factory v0. Подробный handoff и acceptance criteria — docs/NEXT_TASK.md.
