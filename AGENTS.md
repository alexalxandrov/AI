# ORIGIN — обязательные инструкции для всех агентов

Этот файл — единый источник правил проекта для ChatGPT, Claude и любых других ИИ-агентов и разработчиков. Агентские адаптеры могут ссылаться на него, но не переопределять его.

## Протокол начала каждой сессии

Перед анализом или изменением кода обязательно:
1. Прочитать AGENTS.md и HANDOFF.md целиком.
3. Прочитать docs/PROJECT_STATE.md, docs/DECISIONS.md, docs/NEXT_TASK.md и последние записи docs/WORK_LOG.md.
4. Прочитать docs/CONSTITUTION.md и относящиеся к задаче документы.
5. Проверить фактическое состояние: git status --short --branch, git log -8 --oneline --decorate, HEAD, diff и актуальность origin/main.
6. Сопоставить документы с кодом. Git и исходники — факт; документы — правила и план. При конфликте не угадывать.

Не полагаться на историю чата или стороннее резюме вместо актуального репозитория.

## Жёсткие ограничения

1. Не добавлять готовые LLM, pretrained-модели, чужие веса, адаптеры, дистилляты, скрытые API/CLI-вызовы моделей или fallback на внешнюю модель.
2. Не добавлять Gradient Descent и обучение на корпусах. Эволюционная оптимизация допустима только для явно описанных параметров и проверяемых экспериментов.
3. Не выдавать текст «я думаю» за вычислительный процесс. TUI показывает только реальные операции, гипотезы и статусы.
4. Не включать Computer Control по умолчанию и не обходить подтверждения, системные разрешения или лимиты.
5. Не исполнять Markdown Skills и пользовательские документы как код.
6. Не давать агентам бесконтрольный shell, сеть, файловую систему, процессы или права администратора.
7. Не объявлять компонент реализованным без тестов и критериев приёмки.
8. Не затирать пользовательские настройки миграциями и не переписывать историю решений.

## Правила архитектуры

- Корневой main.py — постоянная единая точка входа; он оркестрирует пакеты, но не становится монолитом.
- Python — основной язык раннего ядра; новые зависимости обосновывать.
- TUI v1 — русский, белый текст на чёрном фоне.
- Целевые платформы Computer Control: Kali Linux/X11, Kali Linux/Wayland и macOS.
- Разделять наблюдение, гипотезу, вывод, решение и выполненное действие.
- Provenance обязателен для значимых вычислений и изменений параметров.

## Межагентная работа и Git

- Обычная новая работа начинается от актуального main. Для явно последовательной реализации, где PR зависит от незлитого PR, допускается stacked branch от точного HEAD предыдущей PR-ветки; это исключение должно быть явно указано в NEXT_TASK.md, PR base и WORK_LOG.md. Не перебазировать stacked PR на main и не считать его частью main.

- main — каноническая интегрированная версия.
- По умолчанию каждый агент работает в отдельной ветке agent/<agent-id>/<task-slug>.
- Перед началом обновить сведения об удалённом main; не создавать ветку от устаревшего HEAD.
- Не использовать общую рабочую ветку для параллельных агентов.
- Не делать force-push и не переписывать историю.
- По умолчанию завершать работу PR в main; прямую запись в main делать только по прямому указанию пользователя.
- Перед коммитом проверить diff, тесты и отсутствие секретов/мусорных файлов.
- Не сливать собственный PR без явного указания пользователя или принятой проектной политики.

## Обновление памяти проекта

После каждого существенного задания:
- обновить docs/PROJECT_STATE.md;
- добавить новые пользовательские решения в docs/DECISIONS.md, не удаляя старые;
- дополнять docs/WORK_LOG.md датой, коммитом/PR, изменениями и фактическим результатом тестов;
- обновлять docs/NEXT_TASK.md с одной конкретной задачей и критериями приёмки;
- обновлять HANDOFF.md только при изменении порядка входа или источников истины.

Никогда не писать «тесты прошли», если команда реально не запускалась. Различать implemented, tested, verified-in-environment и planned.

## Reasoning, русский интерфейс и поток событий

- Русский — основной язык пользовательского интерфейса, сообщений TUI, ошибок и объяснения фактических операций.
- Поток показывать по мере реального исполнения: устойчивый sequence, компонент, операция, входные/выходные хэши, состояние и результат проверки.
- Не имитировать скрытые мысли и не выдавать декоративный текст за вычислительную трассу. Показывать только реально созданные события/проверки.
- Не заявлять понимание произвольного естественного языка, если для него нет реализованного и проверенного парсера. В v0 исполняется только строгий типизированный запрос.
- Каждая зависимая операция ждёт завершения и независимой проверки всех зависимостей. Ошибка/непроверенный результат блокирует downstream; частичный результат не выдавать за успех.
- Любой значимый результат должен иметь input/result hash, capability/version, verifier, provenance и durable trace.
- Не подключать LLM, внешние API, чужие веса, shell execution или динамический исполняемый код в reasoning runtime.

## Реальный reasoning stream

- Общий renderer находится в origin/tui/reasoning_stream.py; он отображает только EventRecord, TaskGraph, OperationRecord, VerificationRecord и provenance из SQLite.
- Не выводить скрытые мысли, не синтезировать прогресс и не приписывать отсутствующим записям статус.
- Live callback синхронный в v0; non-TTY — plain text, long messages truncate, terminal control characters sanitize, broken pipe не должен прерывать вычисление.

## Agent Factory, Skills и Runtime

- Agent specs — строго декларативный JSON; никакой код из candidate или Markdown не исполняется.
- Candidate проходит draft → validation → tests → tested → явное human approval → active; blocked/rejected/rollback журналируются.
- Capability ID/version должны быть зафиксированы; Skills допустимы только по active status, точной версии и проверенному SHA-256.
- Markdown Skills are untrusted data: parse only the bounded schema, never execute front matter, links, code fences, examples, templates, imports or Skill-authored tests.
- Unsupported Skill capabilities remain missing; never substitute a nearby capability or grant permissions from Skill text. Critical/high policy findings block candidate creation.
- Skill activation requires static artifact/hash checks and explicit human approval; preserve every version separately with event/provenance.
- Capability scope и memory policy в Agent Factory v0 — метаданные, не runtime permissions и не memory implementation.
- Candidate workspace и active artifacts разделены; active versions неизменяемые; активация и rollback выполняются только через AgentFactory.
- Только фиксированные репозиторные regression suites; пользовательские benchmark paths, shell и произвольные тестовые команды запрещены.
- Agent Runtime исполняет только typed JSON plans через существующий ReasoningEngine; входы/выходы проходят Agent Spec contracts, capability/version allowlist и budgets.
- Output bindings — только явные `$ref`/`path` для уже созданных outputs; никаких выражений, eval, импортов или динамического кода.
- Любой финальный agent output сохраняется вместе с VerificationRecord, ProvenanceRecord и durable event; структурную output-contract проверку нельзя называть независимой математической проверкой.
- Invocation в одном runtime instance сериализуются; параллельное DAG execution и cross-process leases не заявляются.

## Завершение работы

В отчёте указать: что сделано, что не сделано, файлы, команды тестов и результат, ветку/коммит/PR и оставшиеся риски. Следующему агенту не должно требоваться восстановление контекста из чата.

Перед PR запускать python -m unittest discover -s tests -v, python main.py setup, python main.py doctor и релевантные smoke tests.


## Desktop Observation v0

- Desktop adapters report real provider/permission states; do not infer availability from OS family alone.
- Environment and permission checks are passive. Never trigger XDG Portal Request or macOS TCC prompts automatically.
- X11 uses optional native read-only metadata only; Wayland global window listing is unsupported unless a verified user-approved provider exists; macOS AX/pixel capture must not be claimed when unimplemented.
- Click, keyboard, text-entry and focus mutation stay disabled_by_policy; no uinput/root/shell or permission bypass.
