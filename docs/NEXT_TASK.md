# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Завершённая проверка bootstrap на основной машине
Результаты пользовательского запуска за 2026-12-31 записаны в `PROJECT_STATE.md` и `WORK_LOG.md`.
- 9/9 unit tests пройдены на Python 3.14.10.
- setup, doctor, platform и TUI startup/exit выполнены.
- Среда обнаружена как Kali GNU/Linux Rolling / XFCE / X11.
- Компьютер не менялся; Computer Control остался выключен.
- Сырые XDG/DISPLAY/WAYLAND_DISPLAY не были выведены, но фактическая DE/session определена приложением.
- PR #2 исправляет SHA-256 checkout и расширяет CI до Python 3.14.
- Run `53027566625` завершился success на Python 3.11–3.14, включая unit tests, setup, doctor, platform и TUI smoke test.
- PR #2 открыт и ожидает решения о слиянии в main: https://github.com/alexalxandrov/AI/pull/2.

## Следующая инженерная задача — фундаментальные типизированные модели
Создать без внешних LLM и без новых зависимостей, если стандартной библиотеки достаточно:
- `TaskEnvelope`;
- `TaskNode` / `TaskGraph`;
- `OperationRecord`;
- `VerificationRecord`;
- `ProvenanceRecord`;
- `EventRecord`.

Критерии приёмки:
1. JSON round-trip для каждой модели.
2. Валидация обязательных полей, типов, статусов и связей между узлами.
3. Стабильная сериализация ID и timestamp; время в UTC с явной timezone.
4. Отдельные позитивные и негативные тесты, включая циклические графы и ссылки на отсутствующие узлы.
5. Модели не импортируют и не вызывают готовые LLM.
6. Сначала модели и контракты; Event Bus и SQLite storage — следующие отдельные этапы после проверки моделей.

## Ограничения
- Не реализовывать клики и клавиатурный ввод до общего DesktopAdapter, permission diagnostics и conformance-тестов read-only observation.
- Не начинать собственную нейросеть раньше измеримой математической/символической baseline.
- Не добавлять зависимости, если задачу можно решить стандартной библиотекой Python.

## Передача следующему агенту
Обновить PROJECT_STATE.md, DECISIONS.md (только при новом решении), WORK_LOG.md и NEXT_TASK.md. Указать тесты, branch, commit и PR. Не заявлять о проверках, которые не запускались.
