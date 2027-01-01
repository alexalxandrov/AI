# Архитектура ORIGIN

## 1. Точка входа

Корневой main.py — постоянный launcher: setup, диагностика, запуск TUI, диспетчеризация команд и связывание подсистем. Он не должен превращаться в монолит. Реализация функций находится в пакетах origin/.

## 2. Подсистемы

1. Application/Bootstrap — конфигурация, CLI и жизненный цикл.
2. TUI/Event Console — русский поток событий, trace и панели состояния.
3. Reasoning Orchestrator — декомпозиция, планирование, бюджет и остановка.
4. Symbolic Engine — логика, правила, предикаты, графы и доказательные трассы.
5. Mathematical Engine — точная арифметика, алгебра, линейная алгебра, анализ, вероятность и статистика.
6. Search Engine — перебор, эвристики, beam search, backtracking, MCTS.
7. Neural Engine — только собственные архитектуры и веса; без pretrained weights и Gradient Descent.
8. Language Engine — собственные русские токенизация, морфология, синтаксис, семантика и генерация.
9. Memory & Knowledge — рабочая, эпизодическая, семантическая и процедурная память.
10. Verification Engine — повторное вычисление, инварианты, тесты и контрпримеры.
11. Provenance Engine — граф происхождения данных, параметров, операций, выводов и действий.
12. Self-Improvement Engine — кандидаты изменений, benchmarks и rollback.
13. Agent Factory — сборка агентов из проверенных модулей и навыков.
14. Computer Control — наблюдение, планирование, policy gate и выполнение через OS adapters.
15. Skill Registry — импорт, валидация, версии, права, тесты и публикация навыков.
16. Security/Policy — единый контур полномочий, разрешений, лимитов и STOP.

## 3. Платформенная архитектура Computer Control

Высокоуровневые компоненты используют интерфейс DesktopAdapter и CapabilityReport. Платформенные реализации:
- LinuxX11Adapter;
- LinuxWaylandAdapter;
- MacOSAdapter.

Общие модели: WindowRef, UIElementRef, DesktopSnapshot, ActionProposal и ActionResult. Поддерживаемые возможности обнаруживаются во время запуска и могут различаться даже внутри одной платформы.

Детали официальных механизмов и ограничений описаны в docs/PLATFORM_SUPPORT.md. Вызов платформенного адаптера всегда проходит через Policy Gate. Никакой engine или skill не получает прямой доступ к API ОС.

## 4. Поток решения

Пользователь → TUI/CLI → TaskRuntime → SQLite + durable event log → Reasoning Orchestrator → математические/символьные/поисковые engines → Verification → Provenance → результат. TaskRuntime отвечает только за приём задачи, lifecycle, DAG и trace; он не исполняет solver и не запускает параллельные ветви в v0.

Computer Control использует отдельный путь: цель → UI Observation → Action Plan → Preconditions → Policy Check → Approval Gate → OS Adapter → Postcondition Check → Audit.

## 5. Событийная модель

Примеры: task.received, task.decomposed, hypothesis.created, branch.expanded, branch.pruned, operation.started/completed/failed, verification.passed/failed, counterexample.found, provenance.linked, action.proposed/approved/executed/verified, action.blocked, platform.detected, capability.available/unavailable, permission.required/denied, skill.imported/validated/activated/rejected.

Событие содержит ID, время, task/correlation ID, компонент, тип, payload и ссылки provenance. UI отображает только события, созданные реальными операциями.

Типизированные контракты первого ядра расположены в origin/core/models.py. In-process EventBus остаётся тестовым/локальным механизмом. DurableEventBus — origin/core/events.py — записывает событие и fan-out deliveries в SQLite до выдачи publish receipt; consumers подтверждают доставку отдельной транзакцией. Контракт описан в docs/EVENT_BUS.md и docs/DURABLE_EVENT_BUS.md.

## 6. Хранение

SQLite persistence находится в origin/core/storage.py и экспортируется через origin.core.SQLiteStore. Схема версионируется migration ledger; каждая миграция транзакционная. Typed model JSON хранится вместе с нормализованными indexed columns; graph nodes/edges сохраняются атомарно, события append-only и получают sequence. Durable consumer registry и delivery ledger хранят статусы pending/acknowledged. Внешние связи контролируются foreign keys. Полный контракт и API описаны в docs/SQLITE_STORAGE.md.

TaskRuntime в origin/core/task_runtime.py связывает TaskEnvelope, TaskGraph, SQLiteStore, DurableEventBus и ProvenanceRecord. Изменение статуса, создание графа и публикация соответствующего события выполняются в общей SQLite-транзакции. Контракт описан в docs/TASK_RUNTIME.md. TUI и solver пока не подключены.

## 7. ОС и отказоустойчивость

Платформенная специфика скрывается за DesktopAdapter, но реальные различия не маскируются. Permission denied, unsupported, portal unavailable и inaccessible UI имеют отдельные статусы. Неисполняемая capability не должна подменяться небезопасным механизмом.

На headless-сервере desktop control сообщает о недоступности интерактивной сессии. Отсутствие интерфейса не должно ломать reasoning-ядро.
