# Следующая задача ORIGIN

Приоритет: P0
Статус: in progress

## Task Runtime v0 — реализация в PR #7
- Сервис: origin/core/task_runtime.py; API экспортируется из origin.core.
- Обеспечивает атомарный submit, lifecycle статусов, DAG persistence, event trace и provenance.
- FAILED терминальный; повтор — новая дочерняя задача с parent_task_id.
- В v0 нет executor/solver и параллельного исполнения; DAG хранит зависимости.
- Отмена кооперативная, вызывается только на безопасной контрольной точке.
- Добавлены tests/test_task_runtime.py (20 тестов); полный suite — 109 tests. Проверенный code commit 6a846519054918c6cae5e563c64d28c2552aa6113a8287b2260c567b741e26c7; GitHub Actions run 53046959025: success на Python 3.11–3.14, 109/109 tests.
- PR #7 строится поверх PR #6; main не изменён.

## Mathematical/Symbolic Baseline v0 — первый срез в PR #8
- Созданы собственный Rational, явный рекурсивный парсер арифметических выражений, resource limits и audit bundle.
- Benchmark manifest format 1.0.0 / suite 0.1.0 фиксирует положительные, ошибочные и resource-limit кейсы.
- Проверка арифметики использует независимый stdlib Fraction oracle; engine не использует float или Fraction.
- Audit bundle формирует OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord, но пока не сохраняет их в SQLite и не публикует в DurableEventBus.
- Добавлено tests/test_math_symbolic.py. GitHub Actions run 53047650522 завершился success на Python 3.11–3.14; 153/153 теста и setup/doctor/platform/TUI smoke test прошли во всех четырёх jobs.
- PR #8 строится поверх PR #7; main не изменён.

## Simple Equations v0 — первый срез в PR #9
- Отдельный origin/math/equations.py; арифметический expression parser не расширяется.
- Линейная грамматика одной переменной; явное умножение коэффициента на переменную (2*x), точные рациональные/десятичные коэффициенты.
- Классификация unique, none и infinite; явные шаги преобразования.
- Независимая Fraction-проверка подстановкой и audit records.
- Отдельный benchmark format 1.0.0 / suite 0.1.0 с фиксированными корректными, ошибочными и ресурсными случаями.
- Добавлены tests/test_equations.py; GitHub Actions run 53048705246 завершился success на Python 3.11–3.14; 202/202 теста и setup/doctor/platform/TUI smoke test прошли во всех четырёх jobs.
- Audit bundle пока возвращается в памяти и не сохраняется в SQLite/не публикуется в DurableEventBus.
- PR #9 строится поверх PR #8; main не изменён.

## Общий утверждённый объём baseline
1. Точная арифметика и рациональные числа.
2. Безопасный разбор математических выражений.
3. Простые уравнения.
4. Пропозициональная логика.
5. Дедукция по явным правилам.
6. Поиск пути в графах.

## Следующий этап после проверки уравнений
Реализовать Propositional Logic v0: ограниченная формальная грамматика, AST, вычисление таблиц истинности или исчерпывающий перебор с лимитами числа переменных/узлов, явный SAT/UNSAT-результат, независимый versioned benchmark. Не использовать LLM или обучение.

## Ограничения
- Готовые LLM, чужие веса, pretrained models, hidden model APIs, distillation, Gradient Descent и training on corpora запрещены.
- Не начинать собственную нейросеть до измеримой математической/символической baseline.
- Не выполнять task DAG параллельно до отдельного решения после baseline.
- Не подключать TUI к TaskRuntime до готового event view/interaction contract.
- Не реализовывать клики/печать Computer Control до DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Сохранять STOP независимым от reasoning/runtime.

## Передача следующему агенту
Прочитать AGENTS.md/HANDOFF.md и актуальную Git-цепочку. Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md; DECISIONS.md менять только при новом пользовательском решении. Не считать незлитые ветки частью main. Тесты не объявлять пройденными без реального CI/local run.
