# Reasoning Stream TUI v0

## Назначение

Слой представления для реальных durable events, TaskGraph и audit records ORIGIN. Модуль не вычисляет решения, не запускает инструменты и не генерирует объяснения от имени ядра.

## Источники данных

- Live stream: `StreamEvent(sequence, EventRecord)`, callback от `ReasoningEngine.execute`.
- История: `TaskRuntime.get_trace(task_id)`, `SQLiteStore.list_operations`, `SQLiteStore.list_verifications`.
- Граф: сохранённый `TaskGraph`; порядок узлов берётся из `topological_order()`, зависимости — из `TaskNode.dependencies`.
- Provenance: запрашивается отдельно только при `main.py trace TASK_ID --details`.

## Формат потока

Каждая строка содержит durable sequence, время UTC, тип события и фактические поля payload. При наличии отображаются node_id, capability/version, input/result SHA-256, operation status и verification status. События математических и логических baseline маркируются как результат; неизвестные типы остаются нейтральными событиями.

Статус проверки в live stream отображается только когда он записан в payload. PR #14 добавляет в reasoning operation events явные поля operation_status, verification_status, verifier и capability_version. Неизвестные поля не подменяются догадками.

## DAG

Граф выводится в topological order. Для каждого узла показываются его реальные зависимости, capability/version, operation status, verification status и доступные хэши. Если операция или проверка отсутствует, интерфейс показывает «НЕТ ЗАПИСИ», а не предполагает успех.

Blocked node остаётся видимым и содержит список зависимостей. Отсутствие операции не приравнивается к ошибке или успеху.

## Terminal behavior

- Без сторонних UI-зависимостей.
- В stdout non-TTY режиме используется обычный текст без ANSI.
- Строки ограничены шириной renderer; длинные сообщения безопасно сокращаются.
- Управляющие символы из событий удаляются перед выводом.
- Broken pipe закрывает только renderer; не должен прерывать reasoning execution.
- Вывод синхронный и следует durable sequence. Отдельная очередь/backpressure не вводится в v0.

## Provenance

Краткая трасса не раскрывает provenance. Флаг `--details` загружает provenance operation records и их родительские записи по ID; UI отображает source, method и parent IDs. Он не выводит содержимое входных аргументов и результатов целиком.

## Границы

- Это визуализация журналов и структурированных записей, не chain-of-thought.
- Не реализует live refresh отдельного процесса, паузу, отмену или Computer Control.
- Не меняет schema v2.
- Не утверждает, что синхронный callback является независимым UI worker.
