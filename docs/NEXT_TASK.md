# Следующая задача ORIGIN

Приоритет: P0
Статус: ready for implementation after PR #10 CI review.

## Task Runtime v0 — реализовано в PR #7
- Сервис: origin/core/task_runtime.py; API экспортируется из origin.core.
- Обеспечивает атомарный submit, lifecycle статусов, DAG persistence, event trace и provenance.
- FAILED терминальный; повтор — новая дочерняя задача с parent_task_id.
- В v0 нет executor/solver и параллельного исполнения; DAG хранит зависимости.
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

## Propositional Logic v0 — реализовано в PR #10, CI passed
- Parser/AST с операторами NOT, AND, XOR, OR, implication и biconditional.
- Приоритеты и associativity заданы формальной грамматикой; identifiers case-sensitive.
- Полный truth-table evaluation с ограничениями на variables, AST, rows и node evaluations.
- SAT/UNSAT отделено от tautology/contradiction.
- Независимый semantic verifier сверяет каждую строку truth table на общем AST; возвращаются in-memory OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- Versioned benchmark format 1.0.0 / suite 0.1.0 содержит 28 positive, negative и resource cases, каждый запускается дважды.
- Push CI run 53050169289 и PR CI run 53050187258: success на Python 3.11–3.14; 240/240 тестов по Python 3.14 log, все setup/doctor/platform/TUI smoke test jobs прошли.
- Подробная грамматика, ресурсные пределы, границы аудита и CLI описаны в docs/PROPOSITIONAL_LOGIC_V0.md.

## Общий утверждённый объём baseline
1. Точная арифметика и рациональные числа.
2. Безопасный разбор математических выражений.
3. Простые уравнения.
4. Пропозициональная логика.
5. Дедукция по явным правилам.
6. Поиск пути в графах.

## Следующий этап — Explicit Rule Deduction v0
Реализовать минимальный проверяемый механизм вывода по явным правилам:
- данные факты и правила — typed/declarative records, не интерпретация произвольного текста;
- начать с ограниченной Horn-clause формы и positive facts;
- bounded forward chaining с детерминированным порядком применения правил;
- derivation trace для каждого нового факта: правило, входные факты, шаг, parent links;
- обработка повторных фактов и циклов без бесконечного исполнения;
- независимый verifier, который повторно проверяет каждый derivation step;
- фиксированный versioned benchmark с SAT/UNSAT/derived/not-derived, negative и resource-limit cases;
- никаких LLM, обучающих корпусов, gradient descent или скрытого model API.

До начала реализации прочитать актуальные AGENTS.md/HANDOFF.md, PROJECT_STATE.md, DECISIONS.md и WORK_LOG.md; проверить состояние PR #10. Новую ветку строить от HEAD текущей PR-цепочки, не от main.

## После Explicit Rule Deduction
Вернуться к Graph Path Search v0: ограниченный граф, детерминированный BFS/Dijkstra там, где применимо, доказуемый path/cost output, независимая проверка и benchmark. После математической/логической baseline связать solver API с TaskRuntime в отдельном PR; не смешивать реализацию алгоритмов с TUI.

## Ограничения
- Готовые LLM, чужие веса, pretrained models, hidden model APIs, distillation, Gradient Descent и training on corpora запрещены.
- Не начинать собственную нейросеть до измеримой математической/символической baseline.
- Не выполнять task DAG параллельно до отдельного решения после baseline.
- Не подключать TUI к TaskRuntime до готового event view/interaction contract.
- Не реализовывать клики/печать Computer Control до DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Сохранять STOP независимым от reasoning/runtime.
- Audit bundles пока только в памяти; persistence и DurableEventBus integration — отдельная задача.

## Передача следующему агенту
Прочитать AGENTS.md/HANDOFF.md и актуальную Git-цепочку. Репозиторий является источником истины; не считать незлитые ветки частью main. Тесты не объявлять пройденными без реального CI/local run. Журнал WORK_LOG.md дополнять, не переписывать.
