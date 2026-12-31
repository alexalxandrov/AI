# Markdown Skills — пользовательские навыки

Скилл — версионируемое декларативное описание задачи, знаний, ограничений и интерфейсов возможностей. Это не исполняемый плагин. Подробный жизненный цикл: docs/SKILL_LIFECYCLE.md.

## Импорт

    python main.py skills validate ./my_skill.md
    python main.py skills import ./my_skill.md
    python main.py skills list

Импортёр проверяет UTF-8, размер и ограниченные метаданные, считает SHA-256, копирует исходник в skills/inbox и регистрирует pending_review. Активный runtime не меняется.

## Жизненный цикл

inbox → parse → review → integration proposal → candidate → tests → approval → active.

ORIGIN должен уметь изучить Markdown, определить соответствие существующим engines, отметить неподдерживаемые части, предложить интеграцию и проверочные тесты. Если требуется код, он создаётся как изолированный кандидат, а не извлекается из файла и не исполняется напрямую.

## Ограничения

Markdown и кодовые блоки не исполняются. Skill не может менять Конституцию, безопасность, capabilities, разрешения ОС или подтверждения. Новые возможности проходят отдельный review. Запись provenance включает исходный файл, SHA-256, версию, время, статус и историю изменений.

## Целевой формат

Поля id, name, version, description и requested_capabilities; разделы Purpose, Scope, Inputs, Outputs, Preconditions, Rules, Procedure, Verification, Constraints и Tests. Детали: docs/SKILL_LIFECYCLE.md.
