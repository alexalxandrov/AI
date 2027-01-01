# Следующая задача ORIGIN

## P0 — Independent Agent Verification v0

Цель: ORIGIN должен не только передавать результаты между агентами, но и уметь независимо проверять их до признания workflow успешным.

### Исходная база

- Main HEAD: `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`.
- PR #23/#24/#25 включены в main; все PR CI и post-merge main CI зелёные.
- Продуктовые приоритеты: `docs/PRIORITIES.md`.
- Workflow v0: `docs/AGENT_WORKFLOW_V0.md`.
- Текущая проверка AgentRuntime валидирует output contract, но не является независимой: `verification_independent=false`.

### Требования

1. Ввести декларативное обозначение шага-верификатора и строгий verifier input/output contract.
2. Верификатор должен быть отдельным активным агентом с собственной версией, candidate ID и SHA-256; запрещено считать самопроверку тем же agent version независимой.
3. Передать верификатору результат, его provenance, входные данные и проверяемые утверждения/критерии, не подменяя факты выводами исполнителя.
4. Ввести явный итог проверки: `passed`, `failed`, `inconclusive`; фиксировать verifier identity/version, criteria hash, checked artifact hash и evidence.
5. Workflow не может завершиться `succeeded`, если обязательная независимая проверка отсутствует, не пройдена или inconclusive.
6. Ошибка проверки блокирует downstream шаги, зависящие от непроверенного результата.
7. Публиковать реальные события verifier assignment/start/completed/failed в том же русском live stream.
8. Сохранять verification record, provenance и связь с исходным agent execution атомарно.
9. Повтор workflow должен быть идемпотентным; изменение verifier version или проверяемого результата должно менять идентичность проверки.
10. Не называть проверку независимой только на основании другого step_id: проверять distinct agent identity/version и provenance.

### Не входит

- Параллельное исполнение.
- Готовые LLM, чужие веса, дистилляция, Gradient Descent или обучение на корпусах.
- Автоматическое выполнение произвольного кода из workflow.
- Computer Control actions.

### Acceptance

- Unit tests на self-verification rejection, distinct verifier, all three verdicts, missing evidence, changed artifact hash, failed/inconclusive gate, downstream blocking, idempotency and recovery.
- Python 3.11–3.14 CI полностью зелёный.
- Bootstrap, doctor, platform detection и TUI smoke зелёные.
- TUI показывает реального verifier, критерии/хэши и итог на русском.
- Ни один workflow не помечается успешно проверенным без независимого evidence record.

После этого — agent routing/planning v0: выбор подходящего активного агента на основании типизированной задачи, capabilities и контрактов. Computer Control остаётся P2.
