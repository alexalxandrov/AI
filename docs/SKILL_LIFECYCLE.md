# Жизненный цикл Markdown Skills

## 1. Назначение

Пользователь может передать ORIGIN собственный .md-файл и попросить изучить его, зарегистрировать навык, предложить интеграцию и проверить, какие компоненты нужны для полноценной работы. main.py остаётся командной точкой входа, но сам парсинг и жизненный цикл находятся в Skill Manager.

## 2. Что такое Skill

Skill — версионируемое декларативное описание области компетенции, правил, входов/выходов, ограничений, разрешённых инструментов и проверок. По умолчанию это не исполняемый плагин и не произвольный код.

## 3. Целевой формат

Блок метаданных:
- id;
- name;
- version;
- description;
- language;
- compatibility;
- requested_capabilities.

Секции тела:
- Purpose;
- Scope / Out of scope;
- Inputs;
- Outputs;
- Preconditions;
- Knowledge / Rules;
- Procedure;
- Verification;
- Constraints;
- Examples;
- Tests;
- Provenance requirements.

На первом этапе поддерживается ограниченный Markdown и формализованные поля. Расширенный YAML, произвольные include/import и исполняемые шаблоны не разрешаются.

## 4. Импорт и интеграция

1. Пользователь передаёт .md и явно просит импорт.
2. Проверяются размер, UTF-8, метаданные и структура.
3. Вычисляется SHA-256; оригинал помещается в inbox.
4. Skill получает pending_review.
5. Собственный Language/Skill Parser строит структурированное представление.
6. Проверяется, какие capability и engines необходимы.
7. Система формирует отчёт: что уже поддерживается, чего не хватает, какие правила конфликтуют.
8. Создаётся Integration Proposal — план регистрации и тестов.
9. Если нужны новые алгоритмы или код, создаётся отдельный кандидат в sandbox.
10. Кандидат проходит статические проверки, unit/integration tests и benchmark.
11. После проверки и требуемого одобрения skill может стать active.
12. Каждая версия сохраняет provenance; обновление не переписывает историю.

## 5. Полномочия

Skill не может:
- менять Конституцию и Security Policy;
- выдавать себе права ОС или сети;
- включать Computer Control;
- обходить подтверждения;
- вызывать произвольный shell или Python-код;
- загружать готовую LLM/веса;
- менять себя или ядро напрямую.

Новые capabilities рассматриваются отдельно и требуют human approval.

## 6. Автоматическая реализация

Целевой сценарий: «изучи этот skill и интегрируй». ORIGIN должен сам сформировать план интеграции, предложить изменения, создать тестового кандидата, проверить его и объяснить результат. Это не означает автоматическую активацию любого содержимого. Исполняемый код, если он вообще понадобится, генерируется в контролируемом проектном контуре, а не извлекается и запускается из Markdown.

## 7. Статусы

pending_review → parsed → integration_proposed → candidate_built → tested → approved → active.

Дополнительные статусы: rejected, blocked, incompatible, deprecated. Каждый переход журналируется с причиной и субъектом, который его разрешил.


## 8. Использование Skill в Agent Factory v0

Agent Spec может ссылаться на Skill только по `id`, точной `version` и SHA-256. Во время статической проверки фабрика убеждается, что:
- запись присутствует в `skills/registry.json`;
- статус равен `active` (pending_review/parsed/integration_proposed не подходят);
- версия и хэш точно совпадают с immutable Skill reference;
- файл `stored_path` находится внутри project root, не проходит через symlink и его фактический SHA-256 совпадает.

Содержимое Markdown не исполняется и не преобразуется в привилегии. Scope из Agent Spec — только декларативная метаинформация; новые capabilities требуют отдельного human approval.


## 9. Реализация Safe Skill Analysis / Integration v0

Код находится в `origin/skills/manager.py`, публичный API экспортируется через `origin/skills/__init__.py`. Root CLI остаётся `main.py skills`.

- Front matter: strict bounded fields `id/name/version/description`; optional `language`, `compatibility`, JSON-array `requested_capabilities`. Duplicate/unknown fields and duplicate id/version pairs are rejected.
- Required Markdown sections are parsed by headings; duplicate sections and unclosed code fences are rejected. Additional headings remain in the report.
- Analysis verifies the imported source hash and path containment, maps exact requested capability ID/version pairs against CapabilityRegistry and records missing sections.
- Static rule scan identifies instruction override, policy/safety disablement, approval bypass, privilege escalation, shell execution, secret exfiltration, download/execute patterns, protected-core mutation, pretrained model requirements, remote shell pipelines and active HTML embeds.
- External URLs are listed for manual review; no fetching is performed.
- Proposal states: ready, incompatible or blocked. Required sections/capability gaps are incompatible; critical/high policy conflicts block candidate creation.
- Candidate artifact is immutable declarative JSON; it contains no executable source. Static tests verify source/proposal/candidate hashes and pinned capability versions. Examples and Tests content from Markdown is never executed.
- Human approval and static pass are mandatory before activation. Active Markdown bytes are copied to `skills/active/<id>/<version>/`; registry stores exact active path/hash for AgentFactory references.
- Versions coexist by exact id/version; AgentFactory resolves references by exact id/version/SHA-256.
- Lifecycle transitions create EventRecord and ProvenanceRecord in existing SQLite store. File registry state is rolled back if durable event/provenance journaling fails.

CLI flow:

    python main.py skills import ./my_skill.md
    python main.py skills analyze my-skill --version 1.0.0
    python main.py skills propose my-skill --version 1.0.0
    python main.py skills build-candidate my-skill --version 1.0.0
    python main.py skills test my-skill --version 1.0.0
    python main.py skills approve my-skill --version 1.0.0 --approved-by "<reviewer>" --note "Проверено"
    python main.py skills activate my-skill --version 1.0.0 --activated-by "<operator>"

Detailed schema, policy rules, report shape and limitations: `docs/SAFE_SKILL_INTEGRATION_V0.md`.


## 10. Strict CLI validation

`REQUIRED_SKILL_SECTIONS` is exported by `origin.skills` as the canonical section tuple. The root CLI command:

    python main.py skills validate ./my_skill.md

uses the same bounded `parse_skill_markdown` implementation as SkillManager analysis. It emits a JSON report with skill ID/version, source byte size, present/missing required sections, code-fence count, external links, active HTML indication and explicit `untrusted_content=true` / `executed_content=false`.

The command returns exit status 1 when any required section is missing, and 0 only when all required sections are present and non-empty. It does not import, activate, fetch links or execute Markdown examples/tests.

Metadata, identifiers and lifecycle actors reject ASCII control characters including DEL. The package export and parser behavior are covered by unit tests.
