# Состояние проекта ORIGIN

Дата: 2027-01-01.
Репозиторий: https://github.com/alexalxandrov/AI
Каноническая ветка: `main`.

## Текущее состояние Git

- Текущий main: `af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09`.
- PR #17 Safe Skill Analysis / Integration v0 слит 2027-01-01 13:36 UTC.
- PR #17 validation run `53145868216`: success Python 3.11–3.14; 392/392 unit tests on Python 3.14; bootstrap setup, diagnostics, runtime platform detection and TUI smoke test all passed.
- Post-merge main push run `53145975026`: success Python 3.11–3.14.
- PR #18 на исходной Skill-ветке был создан до синхронизации с merge PR #17; его ветка diverged и текущий CI красный. Не сливать PR #18 напрямую.
- Продолжение hardening перенесено в `agent/gpt6/skill-integration-hardening-v0`; оно должно пройти собственный полный CI перед открытием/слиянием следующего PR.

## Назначение и ограничения

ORIGIN — локальная платформа независимого reasoning и создания специализированных агентов.

- Готовые LLM, чужие веса, distillation, hidden model APIs and fallback запрещены.
- Gradient Descent и обучение на корпусах запрещены.
- Разрешены символические, математические, алгоритмические и поисковые методы, собственные нейросетевые архитектуры и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык; TUI — белый текст на чёрном фоне.
- Корневой `main.py` — единая точка входа.
- Markdown Skills — недоверенные декларативные документы; содержимое не исполняется напрямую.
- Computer Control выключен по умолчанию; нужны реальные native permissions, Policy Gate, postcondition checks и независимый STOP.

## Включено в main

- Typed core, EventBus, SQLite persistence/schema v2, DurableEventBus and Task Runtime.
- Math/symbolic baseline: rational parser, linear equations, propositional logic, explicit Horn deduction, graph path search; bounded algorithms, independent verifiers and versioned benchmarks.
- Reasoning Integration v0 and Reasoning Stream TUI v0.
- Agent Factory v0 and Agent Runtime v0.
- Skill Manager v0: bounded Markdown parser, exact versioned capability references, policy findings, candidate lifecycle, explicit human approval, immutable activation artifact, event/provenance audit.

## Текущие ограничения

- Reasoning Integration принимает typed JSON plans; свободное русское естественно-языковое понимание не реализовано.
- Skill policy scanner — bounded lexical screening, not a universal semantic prompt-injection classifier.
- External Skill links are never fetched; Markdown and fenced code are never executed.
- Skill activation does not grant permissions or inject Skill body into Agent Runtime.
- Computer Control adapters and actions are not implemented. No clicks, typing, or window mutation are enabled.
- No pretrained model, model API, corpus training or Gradient Descent in runtime.

## Следующие задачи

1. Завершить Skill validation/import/provenance hardening в отдельном PR после полного CI.
2. Затем: Computer Control observation v0 — common typed contract, read-only platform/capability detection and mocked conformance tests for Kali X11, Kali Wayland and macOS.
3. Только позже — permission-gated reversible actions with postcondition verification and independent STOP.


## Current work — PR #20 Desktop Capability Reporting / Read-only Observation v0

Branch: `agent/gpt6/desktop-observation-v0`, based on main head `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`.

Implemented: typed desktop models; passive platform/session detection; X11 optional python-xlib window metadata; Wayland passive XDG Portal presence check (no Request); macOS optional Quartz window metadata and TCC preflight (no prompt); root CLI commands `desktop capabilities` and `desktop observe`; 20 provider/model tests and 3 CLI tests. Actions remain disabled_by_policy. CI pending.

CI baseline: PR #19 Skill audit hardening CI run 53146531311 passed Python 3.11–3.14 with 395/395 tests on Python 3.14; main push run 53146620512 also passed. Current main HEAD before PR #20: 68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870.

Limitations: X11 requires optional python-xlib; Wayland global window list is not portable and remains unsupported; macOS AX tree and pixel capture are not implemented, and window metadata may be degraded without Screen Recording. No click/type/focus mutation, root, uinput, shell or bypass.


## Current work — PR #20 Desktop Capability Reporting / Read-only Observation v0

Branch: `agent/gpt6/desktop-observation-v0`, based on main head `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`.

Implementation includes:
- Typed platform, capability, window, UI element and desktop snapshot models.
- Passive platform/session detection with XDG_SESSION_TYPE priority and read-only os-release parsing.
- Linux/X11: optional python-xlib read-only EWMH/window metadata provider; no input APIs.
- Linux/Wayland: passive XDG Portal service preflight only; no Request/permission dialog; global window list unsupported in portable v0.
- macOS: optional PyObjC Quartz window metadata; Accessibility and Screen Recording preflight only; no TCC prompt. Window metadata is degraded if Screen Recording cannot be confirmed; AX tree/pixel capture remain unimplemented.
- CLI `main.py desktop capabilities` and `main.py desktop observe`.
- Actions pointer_click, keyboard_input, text_entry and window_focus are disabled_by_policy.
- 21 adapter/model tests + 3 CLI tests; full CI pending.

CI baseline: PR #19 run `53146531311` and main push run `53146620512` both passed Python 3.11–3.14; 395/395 tests on Python 3.14.

Limitations: X11 requires optional python-xlib; Wayland global window inventory is unsupported; macOS AX tree and pixel capture are not implemented; no input or desktop mutation exists in v0.
