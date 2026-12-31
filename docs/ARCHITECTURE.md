# Архитектура ORIGIN

## 1. Точка входа

Корневой main.py — постоянный launcher: setup, диагностика, запуск TUI, диспетчеризация команд и связывание подсистем. Он не должен превращаться в монолит. Реализация функций находится в пакетах origin/.

## 2. Подсистемы

1. Application/Bootstrap — конфигурация, CLI, жизненный цикл.
2. TUI/Event Console — русский поток событий, команды, trace и панели состояния.
3. Reasoning Orchestrator — декомпозиция, планирование, бюджет и остановка.
4. Symbolic Engine — логика, правила, предикаты, графы и доказательные трассы.
5. Mathematical Engine — точная арифметика, алгебра, линейная алгебра, анализ, вероятность и статистика.
6. Search Engine — перебор, эвристики, beam search, backtracking, MCTS.
7. Neural Engine — только собственные архитектуры/веса; без pretrained weights и Gradient Descent.
8. Language Engine — собственные русские токенизация, морфология, синтаксис, семантика и генерация.
9. Memory & Knowledge — рабочая, эпизодическая, семантическая и процедурная память.
10. Verification Engine — повторное вычисление, инварианты, тесты и контрпримеры.
11. Provenance Engine — граф происхождения данных, параметров, операций, выводов и действий.
12. Self-Improvement Engine — кандидаты изменений, benchmark, сравнение и rollback.
13. Agent Factory — сборка агентов из проверенных модулей и навыков.
14. Computer Control — OS adapters, наблюдение, планирование, policy gate и выполнение.
15. Skill Registry — импорт, валидация, версии, права, тесты и публикация навыков.

## 3. Поток решения

Пользователь → TUI → Task Model → Reasoning Orchestrator → инструменты/поиск → Verification → результат + Provenance → TUI.

Computer Control использует отдельный путь: цель → UI Observation → Action Plan → Preconditions → Policy Check → Approval Gate → OS Adapter → Postcondition Check → Audit.

Агент или skill не вызывают OS Adapter напрямую. Все запросы проходят через policy gate.

## 4. Событийная модель

Примеры: task.received, task.decomposed, hypothesis.created, branch.expanded, branch.pruned, operation.started/completed/failed, verification.passed/failed, counterexample.found, provenance.linked, action.proposed/approved/executed/verified, skill.imported/validated/activated/rejected.

Событие содержит ID, время, task/correlation ID, компонент, тип, payload и ссылки provenance. UI отображает события, созданные реальными операциями.

## 5. Хранение и ОС

Сначала JSON-конфигурация и JSONL-журнал, затем SQLite для задач, трасс, знаний, реестров и provenance. Артефакты хранятся с контрольными суммами.

OSAdapter изолирует платформенную специфику. X11, Wayland, macOS и Windows имеют разные модели доступа. Сначала реализуется один проверенный адаптер; на headless-сервере desktop control сообщает о недоступности.
