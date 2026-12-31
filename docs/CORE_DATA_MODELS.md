# Типизированные контракты данных ORIGIN

Статус: первый набор моделей реализован в origin/core/models.py. Контракт не зависит от Pydantic, БД, Event Bus или LLM. Модели не выполняют вычисления reasoning и не исполняют действий.

## Общие правила

- Все записи — frozen dataclasses; вложенные JSON-объекты копируются и рекурсивно замораживаются.
- ID генерируется как UUID4 при создании объекта, если не передан извне. Переданный ID сохраняется, чтобы ссылки и импортированные записи не менялись при сериализации.
- Временные метки принимают только timezone-aware datetime/ISO-8601. Внутри нормализуются в UTC; JSON использует фиксированную микросекундную точность и суффикс Z.
- JSON-поля допускают только null, string, boolean, integer, конечный float, массив и объект со строковыми ключами. NaN, Infinity и произвольные Python-объекты отклоняются.
- to_dict(), to_json(), from_dict() и from_json() доступны у каждой модели. Сериализация сортирует ключи; JSON round-trip сохраняет ID и метки времени.
- Неизвестные поля при from_dict() отклоняются, чтобы несовместимая схема не теряла данные молча. Эволюция контрактов требует явных версий/миграций на уровне последующих подсистем.

## Перечень моделей

### TaskEnvelope

Входной конверт задачи: source_text, request_source, task_type, goal, task_id, correlation_id, input_sha256, status, inputs, constraints, acceptance_criteria, budget, parent_task_id, created_at.

SHA-256 source_text вычисляется автоматически. Если digest передан явно, он должен совпасть с текстом. Пустой запрос запрещён. Начальный статус — queued; допустимы queued, running, succeeded, failed, blocked, cancelled, needs_clarification, unsupported.

### TaskNode и TaskGraph

TaskNode описывает узел: node_id, node_type, title, objective, status, dependencies, parent_node_id, reason, metadata. Статусы соответствуют протоколу: queued, running, succeeded, failed, blocked, pruned, cancelled, needs_review.

TaskGraph связывает task_id с упорядоченным набором узлов. Проверяются уникальность ID, существование ссылок dependencies и parent_node_id, отсутствие self-reference и циклов как в графе зависимостей, так и в иерархии parent. topological_order() выдаёт детерминированный порядок узлов; при равной готовности сохраняется порядок исходного списка.

### OperationRecord

Аудит запланированной или реально выполненной операции: operation_id, task_id, node_id, engine_id, engine_version, algorithm, status, created_at, started_at, finished_at, input_hashes, result_hash, arguments, preconditions, counters, deterministic, seed, output, verification_ids, provenance_ids и event_ids.

Статусы: planned, running, succeeded, failed, blocked, skipped, unverified. Для running нужен started_at и запрещён finished_at. Для завершённых статусов нужен finished_at; succeeded, failed и unverified дополнительно требуют started_at. Временной порядок проверяется. Хеши должны быть SHA-256 hex; seed — неотрицательное целое число. Блокирование/пропуск может завершиться без старта.

### VerificationRecord

Результат проверки конкретного subject_type/subject_id: verifier, method, verification_id, status, task_id, independent, evidence, details, checked_at. Статусы: passed, failed, inconclusive, not_run. Признак independent — декларация вызывающего кода, не доказательство независимости.

### ProvenanceRecord

Происхождение конкретного subject: subject_type, subject_id, origin_type, source, provenance_id, method, method_version, parent_ids, artifact_sha256, details, created_at. Типы происхождения: user_input, measured_data, derived_value, algorithm_constant, evolved_parameter, imported_knowledge, external_observation, system_default. Модель проверяет формат и self-parent, но существование parent_ids будет проверяться слоем хранилища/графа provenance.

### EventRecord

Факт события: event_id, occurred_at, component, event_type, task_id, correlation_id, message, payload, provenance_ids. Создание записи само по себе не записывает событие в журнал и не доказывает, что операция действительно произошла; Event Bus будет создавать EventRecord только на подтверждённых переходах состояния.

## Границы текущего этапа

Здесь не реализованы Event Bus, SQLite, миграции БД, брокер, планировщик, Reasoning Engine, policy gate и Computer Control. Следующий этап — Event Bus с task_id/correlation_id; SQLite storage будет отдельной работой после определения транзакционной модели событий.
