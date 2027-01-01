# Состояние проекта ORIGIN

Дата: 2027-01-01.
Репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: `main`.

## Git state

- Main HEAD: `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`.
- PR #17 and #19 are merged.
- PR #18 was closed as superseded after its valid hardening commits were transferred to PR #19.
- PR #19 validation run `53146531311`: Python 3.11–3.14 green; 395/395 tests on Python 3.14; bootstrap, doctor, platform detection and TUI smoke all green.
- Main post-merge run `53146620512`: success.
- Current branch `agent/gpt6/computer-observation-v0`; planned PR #20, CI pending.

## Purpose and hard constraints

ORIGIN is a local platform for independent reasoning and specialized agent construction.

- No ready-made LLM, copied pretrained weights, distillation, hidden model APIs or runtime fallback.
- No Gradient Descent or corpus training.
- Symbolic, mathematical, algorithmic and search methods are allowed; own neural architectures and evolutionary optimization of explainable parameters remain future work.
- Russian is primary interaction language; root `main.py` is the only supported entrypoint.
- Markdown Skills are untrusted declarative documents, never executed as authored code.
- Computer observation starts read-only. No actions are implemented in PR #20.
- No permission prompts, root/uinput bypass, automatic package installs or hidden background monitoring.

## Implemented

- Typed core models, event bus, SQLite schema v2, durable event delivery, task runtime.
- Exact arithmetic, equations, propositional logic, explicit Horn deduction, graph path search; bounded algorithms and independent verifiers.
- Reasoning Integration and Russian Reasoning Stream TUI.
- Agent Factory and Agent Runtime with isolated candidates, immutable specs, validation, regression tests, explicit approval and rollback.
- Skill import, bounded Markdown parsing, strict CLI validation, exact capability refs, policy screening, explicit candidate/approval/activation lifecycle and SQLite provenance audit.
- Desktop environment detection, capability report, read-only X11 and macOS window metadata observation, Wayland consent boundary.

## Current PR #20 boundaries

- X11: reads visible top-level window metadata, capped at 256 records; optional python-xlib is not installed automatically.
- Wayland: no global window list; no portal/ScreenCast session is created.
- macOS: Accessibility and Screen Recording permission checks are non-prompting; metadata only after preflight authorization.
- Pixel capture, pointer input, keyboard input and window mutation are disabled by policy.
- No active window changes, clicks, typing, shell, subprocess or privileged input injection.

## Next

After PR #20 passes CI, prepare PR #21 for a separate permission-gated, reversible action interface with explicit approval, postcondition verification, durable provenance and independent STOP.

## Приоритет пользователя — зафиксирован 2027-01-01

Приоритеты развития ORIGIN уточнены пользователем и имеют преимущество над расширением Computer Control:

1. **Потоковое мышление на русском языке** — живое отображение реальных этапов выполнения: постановка задачи, декомпозиция, гипотезы, ветви, вычисления, проверки, промежуточные результаты, ошибки и пересмотр. Не генерировать фиктивную цепочку рассуждений и не раскрывать скрытые внутренние рассуждения; показывать проверяемые события, действия и артефакты.
2. **Агентная архитектура и оркестрация** — специализированные агенты, распределение задач, передача результатов, согласование интерфейсов, независимая проверка, контроль качества и отказоустойчивость.
3. **Фабрика агентов** — создание новых специализаций и инструментов, изолированная сборка кандидатов, тестирование, бенчмарки, улучшение, явное утверждение и rollback.
4. **Собственное ядро рассуждений** — символические, математические, алгоритмические, поисковые методы и собственные нейросетевые эксперименты в рамках Конституции проекта.
5. **Computer Control** — вспомогательная инфраструктура для агентов; не должна вытеснять первые четыре направления.

Русский — основной язык событий, TUI, сообщений агентов, ошибок, диагностики и пользовательского взаимодействия. Англоязычные идентификаторы API допустимы, но человекочитаемые описания должны быть русскими.

## Текущий следующий фокус

Перед дальнейшим расширением desktop observation провести аудит существующего Reasoning Stream, Agent Factory и Agent Runtime. На основании фактического кода и тестов определить минимальный следующий вертикальный срез: сквозная потоковая задача на русском языке с несколькими специализированными агентами, передачей структурированных результатов, независимой проверкой, provenance и сохранением событий в существующей SQLite/DurableEventBus. Не создавать параллельную систему хранения и не имитировать скрытый chain-of-thought.

