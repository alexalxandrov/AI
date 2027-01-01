# Agent Factory v0

## Назначение

Agent Factory v0 создаёт, проверяет, одобряет, активирует и откатывает декларативные спецификации специализированных агентов. Она собирает агента только из уже существующих проверенных capability. Исполнение активной спецификации выполняет отдельный Agent Runtime v0 через ReasoningEngine; фабрика не содержит собственного executor. Пользовательские спецификации, Markdown Skills и benchmark-файлы не исполняются как код.

Код кандидата в v0 не генерируется. Candidate artifact — неизменяемая JSON-спецификация; активация публикует её в отдельное пространство `agents/active/<agent_id>/<version>/`. Активный reasoning runtime не модифицируется.

## Формат Agent Spec 1.0.0

Пример — `examples/agent-spec.json`.

Обязательные поля:
- `agent_id`, `name`, `version`, `description`, `purpose`;
- `autonomy_level`: только A0 или A1 в v0;
- `memory_policy`: `none`, `task_scoped` или `ephemeral`, лимит байтов и retention seconds;
- `capabilities`: 1–16 ссылок с точными `capability_id`, `version` и явным непустым `scope`;
- `skill_refs`: до 16 ссылок на точную версию и SHA-256 Skills;
- `input_contract`, `output_contract`: ограниченная схема JSON;
- `budgets`: `max_operations` (1–64), `max_input_bytes` (до 65536), `max_output_bytes` (до 1000000).

Спецификация ограничена 64 KiB. Парсер отклоняет неизвестные поля, дублирующиеся JSON keys, невалидные версии, повторяющиеся capability/skill IDs, некорректные ссылки, неоднозначные и чрезмерно глубокие контракты, некорректные бюджеты и неподдерживаемые уровни автономности. SHA-256 вычисляется по каноническому JSON с сортировкой ключей. Candidate ID детерминированно выводится из SHA-256 спецификации.

Scope фиксируется в спецификации для аудита и последующего Policy Gate, но в v0 **не выдаёт системные разрешения** и не расширяет runtime capabilities. A0/A1 — декларация; реальные действия ОС и Computer Control остаются выключенными. Политика памяти сохраняется как метаданные; отдельное хранилище памяти агента пока не создаётся.

## Контракты входа и выхода

Поддерживаемая подмножина типов: object, array, string, integer, number и boolean. Поддерживаются required, properties, items, enum, maxLength, maxItems, minimum и maximum. Объекты закрытые: неизвестные поля отклоняются. Ограничены глубина и число проверок.

После активации:
- `prepare_execution_request(agent_id, inputs, operations)` проверяет input contract и размер входа;
- в аргументах операций поддерживаются только явные ссылки `{"$input":"field.path"}`;
- каждый узел обязан использовать capability из активной спецификации с точной версией;
- количество операций не превышает `max_operations`;
- итоговый план дополнительно проходит `validate_request` из ReasoningEngine;
- request_id детерминированно связывает версию агента, вход и план;
- `validate_agent_output(agent_id, output)` проверяет output contract и `max_output_bytes`.

Подготовленный план — обычный typed JSON request. Его исполняет существующий `ReasoningEngine`, не Agent Factory. Фабрика не создаёт альтернативный executor и не заявляет свободное понимание естественного языка.

## Skill references

Skill можно включить только по точному `id`, `version` и SHA-256, если запись в `skills/registry.json` имеет статус `active`. Фабрика проверяет уникальность ID, наличие исходного файла под корнем проекта и повторно вычисляет его SHA-256. `pending_review`, отсутствующий, несовпадающий или изменённый Skill блокирует кандидата. Содержимое Markdown не интерпретируется как исполняемые инструкции.

## Жизненный цикл

`draft → validation → tests → tested → approved → active`.

Разрешены также `rejected`, `blocked` и `rolled_back`. Переходы проверяются таблицей допустимых состояний; кандидата нельзя активировать до успешной валидации и явного одобрения с именем субъекта и заметкой.

Каждый переход:
- атомарно обновляет JSON candidate file через временный файл + fsync + replace;
- записывает durable EventRecord в существующий SQLite/DurableEventBus;
- добавляет ProvenanceRecord с хэшем спецификации и ссылкой на предыдущую запись provenance.

Кандидаты находятся в `agents/candidates/<candidate_id>/candidate.json`. Активные версии неизменяемы и хранятся отдельно. `current.json` указывает активную версию и историю последних 32 переключений. Новая версия переводит прежнюю active-кандидатуру в rolled_back; rollback возвращает указатель только на ранее активированный артефакт, повторно проверив его capability/skill references и SHA-256.

Пути ограничены корнем проекта; symlink-компоненты запрещены. JSON records имеют верхние пределы размера и проверяются при чтении.

## Regression gate

Перед статусом tested запускаются только фиксированные репозиторные benchmark suites:
1. exact arithmetic;
2. linear equations;
3. propositional logic;
4. Horn deduction;
5. graph path search;
6. reasoning integration.

Каждая suite обязана вернуть полный успешный и детерминированный отчёт. Пользовательский JSON не может указать runner, команду, модуль или исполняемый тест. При любой ошибке candidate становится blocked; регрессия не может быть пропущена через approval.

## CLI

Создать кандидата:

    python main.py agents create examples/agent-spec.json

Проверить статическую спецификацию и шесть baseline suites:

    python main.py agents validate <candidate_id>

Явно одобрить и активировать:

    python main.py agents approve <candidate_id> --approved-by "<reviewer>" --note "Проверено"
    python main.py agents activate <candidate_id> --activated-by "<operator>"

Посмотреть кандидатов и один candidate:

    python main.py agents list
    python main.py agents show <candidate_id>

Подготовить reasoning request из активного агента. Операции могут ссылаться на input contract через `$input`:

    python main.py agents prepare arithmetic-helper inputs.json operations.json

Полученный JSON передаётся существующему исполнителю:

    python main.py reason request.json

Проверить выход:

    python main.py agents check-output arithmetic-helper output.json

Откатить версию:

    python main.py agents rollback arithmetic-helper --target-version 0.1.0 --rolled-back-by "<operator>"

Запустить все фиксированные suites вручную:

    python main.py agents benchmarks

## Границы v0

- Нет генерации или исполнения произвольного Python/Markdown кода.
- Нет автоматической активации и нет одобрения от самого кандидата.
- Scope не grant-ит permissions; нет Policy Gate интеграции для новых прав.
- Memory policy только документируется.
- Нет собственного agent process, scheduler, multi-agent delegation или persistent agent memory.
- Нет нового event schema/migration; используются текущие EventRecord, ProvenanceRecord, SQLiteStore и DurableEventBus.
- Нет LLM, pretrained weights, hidden model APIs, Gradient Descent, corpus training или imitation learning.


## Recovery and concurrency

Durable event records carry the full immutable candidate snapshot for each lifecycle state. SQLite event/provenance journal is authoritative; JSON workspace files are recoverable snapshots. On read, AgentFactory restores missing or stale candidate JSON from the latest durable candidate event. An orphan JSON file without a durable creation event is ignored and replaced on the next create attempt. A single writer process per project is assumed in v0; multi-process file locks/leases are not implemented.
