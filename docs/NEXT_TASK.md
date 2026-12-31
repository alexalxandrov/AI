# Следующая задача ORIGIN

Приоритет: P0
Статус: ready

## Часть A — проверить текущий platform bootstrap и handoff
1. Запустить python -m unittest discover -s tests -v.
2. Запустить python main.py setup, python main.py doctor и python main.py platform.
3. Проверить миграцию config v2 → v3 на fixture и сохранение пользовательских параметров.
4. На основной Kali-машине зафиксировать read-only данные: distro ID/PRETTY_NAME из /etc/os-release; XDG_SESSION_TYPE; XDG_CURRENT_DESKTOP/DESKTOP_SESSION; наличие DISPLAY и WAYLAND_DISPLAY.
5. Не устанавливать пакеты и не менять настройки ОС. Записать реальные результаты в PROJECT_STATE.md и WORK_LOG.md.

## Часть B — фундаментальные типизированные модели
Создать:
- TaskEnvelope;
- TaskNode / TaskGraph;
- OperationRecord;
- VerificationRecord;
- ProvenanceRecord;
- EventRecord.

Критерии: JSON round-trip; валидация обязательных полей/статусов; стабильные ID/timestamp; тесты корректных и некорректных данных; отсутствие зависимостей от готовых LLM. Затем реализовать Event Bus с task_id/correlation_id и SQLite storage с миграциями.

## Ограничения
Не реализовывать клики и клавиатурный ввод до общего DesktopAdapter, permission diagnostics и conformance-тестов read-only observation. Не начинать собственную нейросеть раньше измеримой математической/символической baseline.

## Передача следующему агенту
Обновить PROJECT_STATE.md, DECISIONS.md (только при новом решении), WORK_LOG.md и NEXT_TASK.md. Указать тесты, branch, commit и PR. Не заявлять о проверках, которые не запускались.
