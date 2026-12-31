# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Task Runtime v0 — реализация в PR #7
- Сервис: origin/core/task_runtime.py; API экспортируется из origin.core.
- Обеспечивает атомарный submit, lifecycle статусов, DAG persistence, event trace и provenance.
- FAILED терминальный; повтор — новая дочерняя задача с parent_task_id.
- В v0 нет executor/solver и параллельного исполнения; DAG хранит зависимости.
- Отмена кооперативная, вызывается только на безопасной контрольной точке.
- Добавлены tests/test_task_runtime.py (20 тестов); полный suite — 109 tests. Проверенный code commit 6a846519054918c6cae5e563c64d28c2552aa6113a8287b2260c567b741e26c7; GitHub Actions run 53046959025: success на Python 3.11–3.14, 109/109 tests.
- PR #7 строится поверх PR #6; main не изменён.

## Следующая задача — Mathematical/Symbolic Baseline v0
Утверждённый пользователем состав:
1. Точная арифметика и рациональные числа.
2. Безопасный разбор математических выражений.
3. Простые уравнения.
4. Пропозициональная логика.
5. Дедукция по явным правилам.
6. Поиск пути в графах.

### Первый этап baseline
- Создать версионированный benchmark format и независимые oracles.
- Зафиксировать детерминированные test cases, expected outputs/proofs, error cases и resource budgets до сравнения алгоритмов.
- Реализовать точную арифметику на rational numbers без float drift.
- Добавить expression parser на явной грамматике; не использовать eval/exec.
- Записывать OperationRecord, VerificationRecord, EventRecord и provenance для значимых вычислений.
- Проверять повторным независимым вычислением; измерять correctness, completeness, determinism и resource use.
- Сначала арифметика/парсер, затем уравнения; логика и graph search — отдельные следующие подэтапы.

## Ограничения
- Готовые LLM, чужие веса, pretrained models, hidden model APIs, distillation, Gradient Descent и training on corpora запрещены.
- Не начинать собственную нейросеть до измеримой математической/символической baseline.
- Не выполнять task DAG параллельно до отдельного решения после baseline.
- Не подключать TUI к TaskRuntime до готового event view/interaction contract.
- Не реализовывать клики/печать Computer Control до DesktopAdapter, permission diagnostics и read-only observation conformance tests.
- Сохранять STOP независимым от reasoning/runtime.

## Передача следующему агенту
Прочитать AGENTS.md/HANDOFF.md и актуальную Git-цепочку. Обновить PROJECT_STATE.md, WORK_LOG.md и NEXT_TASK.md; DECISIONS.md менять только при новом пользовательском решении. Не считать незлитые ветки частью main. Тесты не объявлять пройденными без реального CI/local run.
