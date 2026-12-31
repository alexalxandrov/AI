# Следующая задача ORIGIN

Приоритет: P0
Статус: ready for implementation after PR #11 CI review.

## Task Runtime v0 — реализовано в PR #7
- Сервис: origin/core/task_runtime.py; API экспортируется через origin.core.
- Атомарный submit, lifecycle статусов, DAG persistence, event trace и provenance.
- FAILED терминальный; повтор — новая дочерняя задача с parent_task_id.
- DAG хранит зависимости; исполнитель и параллельное выполнение в v0 не реализованы.
- Отмена кооперативная, вызывается только на безопасной контрольной точке.
- CI run 53046959025: success на Python 3.11–3.14, 109/109 tests; setup/doctor/platform/TUI smoke test прошли.

## Mathematical/Symbolic Baseline v0 — реализовано в PR #8
- Собственные Rational, bounded recursive-descent parser, exact decimal literals и resource limits.
- Independent stdlib Fraction oracle и audit records.
- Benchmark format 1.0.0 / suite 0.1.0.
- CI run 53047650522: success на Python 3.11–3.14; 153/153 теста и setup/doctor/platform/TUI smoke test прошли.

## Simple Equations v0 — реализовано в PR #9
- Отдельный parser/solver линейных уравнений одной переменной; точные рациональные коэффициенты.
- Классификация unique, none и infinite; явные шаги преобразования.
- Независимая Fraction-проверка и in-memory audit records.
- Benchmark format 1.0.0 / suite 0.1.0.
- CI runs 53048705246 и 53048838253: success на Python 3.11–3.14; 202/202 теста.

## Propositional Logic v0 — реализовано в PR #10
- Parser/AST с операторами NOT, AND, XOR, OR, implication и biconditional.
- Полный truth-table evaluation с лимитами, SAT/UNSAT и tautology/contradiction.
- Независимая семантическая проверка всех строк на общем AST; in-memory audit records.
- Versioned benchmark format 1.0.0 / suite 0.1.0, 28 кейсов.
- Push CI run 53050270201 и PR CI run 53050272113: success на Python 3.11–3.14; 240/240 тестов.

## Explicit Rule Deduction v0 — реализовано в PR #11, CI passed
- Typed Atom и Rule records; входные факты только ground.
- Положительные range-restricted Horn clauses; переменные обозначаются ?x.
- Детерминированный round-based forward chaining с canonical rule/fact order и set semantics.
- Трасса каждого нового факта: применённое правило, binding map, premise fact IDs, round, conclusion fact ID.
- Повторные выводы дедуплицируются; циклы завершаются без бесконечной генерации.
- Независимый verifier проверяет каждый вывод и полноту fixed-point closure.
- In-memory OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord.
- Versioned benchmark format 1.0.0 / suite 0.1.0: 31 положительный, отрицательный, invalid и resource-limit кейс.
- Push run 53051445689 и PR runs 53051450896 / 53051452027: success на Python 3.11–3.14; 281/281 tests по Python 3.14 log; все четыре jobs прошли setup/doctor/platform/TUI smoke test.
- Подробная семантика, ограничения и границы описаны в docs/EXPLICIT_RULE_DEDUCTION_V0.md.

## Следующий этап — Graph Path Search v0
Реализовать ограниченную, проверяемую работу с ориентированным/неориентированным графом:
- typed graph / node / edge data; никаких автоматических действий над ПК;
- deterministic BFS для невзвешенного shortest path и Dijkstra для неотрицательных весов;
- явное определение поведения при равных стоимостях и повторных рёбрах;
- результат содержит путь, суммарный вес, visited/expanded metrics и причину недостижимости;
- независимый verifier проверяет существование каждого ребра и точную стоимость пути; при shortest-path claim проверяет оптимальность отдельно;
- versioned benchmark с найденными/ненайденными путями, равными маршрутами, циклами, отрицательными весами, ошибочными входами и resource limits;
- детерминированные лимиты узлов, рёбер и расширений.

После Graph Path Search — отдельный PR на Reasoning Integration v0: ограниченный TaskRuntime orchestration, выбор уже существующих solver/deduction/search методов, проверяемые intermediate artifacts, provenance и полный trace. Не смешивать алгоритмы, TUI и Computer Control в одном изменении.

## Ограничения
- Готовые LLM, чужие веса, pretrained models, hidden model APIs, distillation, Gradient Descent и training on corpora запрещены.
- Не начинать собственную нейросеть до измеримой математической/символической baseline.
- Не выполнять task DAG параллельно до отдельного решения после baseline.
- Не подключать TUI к TaskRuntime до готового event view/interaction contract.
- Не реализовывать клики/печать Computer Control до DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Сохранять STOP независимым от reasoning/runtime.
- Audit bundles пока только в памяти; persistence и DurableEventBus integration — отдельная задача.

## Передача следующему агенту
Прочитать AGENTS.md/HANDOFF.md и актуальную Git-цепочку. Репозиторий — источник истины; не считать незлитые ветки частью main. Тесты не объявлять пройденными без реального CI/local run. WORK_LOG.md дополнять, не переписывать.
