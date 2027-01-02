# Состояние проекта ORIGIN

Дата актуализации: 2027-01-01  
Репозиторий: https://github.com/alexalxandrov/AI  
Каноническая ветка: `main`  
Текущий проверенный HEAD main: `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35` (PR #40 merged; post-merge CI #53199675664 success).

## Текущая рабочая ветка P0

- Branch: `agent/gpt6/p0-graph-horn-branch-evidence-v1`.
- Последний commit: `dff7f0868261e02c9fa64b7d14b685b17def350340209c65eddae44de9f04742`; CI #912 failure на Python 3.11–3.14 из-за отсутствующего test helper `request()` в `AgentPlannerRecipeVerifierTests`. Исправление теста подготовлено на текущей ветке; повторный CI ожидается.
- CI #910 подтвердил Graph/Horn semantic preflight без side effects при повреждённой поздней trace row.
- Следующий инкремент добавляет fail-closed terminal workflow history validation. P0 остаётся открытым; `main` не изменялся.

## Последние интеграции

- PR #23 — `docs/PRIORITIES.md`: продуктовые приоритеты закреплены. Merge `6a61b846832a1af3e1ed5d0aa84606e76425865a816f7985a165823ec4f1e952`; CI success.
- PR #24 — русский live stream жизненного цикла AgentRuntime. Merge `5728af5941062b0946b22b1c39c2f9c8be922a185ae4660cc105a1e699c93bcb`; Python 3.11–3.14 и post-merge CI success.
- PR #25 — AgentCoordinator / multi-agent workflow v0. Merge `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`; PR и post-merge CI success.
- PR #26 — актуализация PROJECT_STATE/NEXT_TASK/WORK_LOG/DECISIONS/HANDOFF. Merge `ce5ba7cc4570eb4a6de0849ce9e1ac04385e0ed7b568f3fef1a91b3820fef9ee`; CI success.
- PR #27 — независимая capability `math.verify_rational`. Merge `7467b81d51295386c36c96a9450d90ce6a4a9136809e56fb5566029313463519`; PR/push/post-merge CI success.
- PR #28 — обязательный independent verifier gate в AgentCoordinator. Merge `39439fa265a93d661a17526acdacfec216241f87ccf6a1b4b776a92dba7f9764`; PR CI `53155890859`, push CI `53155888788`, post-merge main CI `53155969631`: все success на Python 3.11–3.14.
- PR #29 — синхронизация состояния и handoff после verifier gate. Merge `06651a09b0374a17f688e3a43932feddac000b2d3ff2c00db0abdf4189a56ea6`; PR CI success.
- PR #30 — Agent Planner & Explicit Approval Gate v0. Squash merge `39ab98977e08c1f283f1b3f188e3e40c80fbd8a9c946f58fc02c768d89033dd0`; PR CI `53158005715`, push CI `53158003555`, post-merge main CI `53158080740`: success Python 3.11–3.14.
- PR #32 — Independent STOP & Workflow Cancellation v0. Squash merge `2643fa16f85200f8835cc6a1f7dde519f9d07cb2ae3469bf079c4380186a33f6`; PR CI `53161362632`, push CI `53161357760`, post-merge main CI `53161505987`: success Python 3.11–3.14.
- PR #35 — Deterministic Reasoning Recipes & Independent Verifier Coverage v0. Merge commit `7f679c3a73f1246dfd91dbf5d393b728dcb22e4db026986aa1437c083a912e04`; added typed recipe compiler and executor/verifier workflow support.
- PR #36 — Durable hypotheses and Russian reasoning branches. Merge commit `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`; CI #53171299724 passed Python 3.11–3.14 with 465 tests per interpreter and bootstrap/doctor/platform/TUI smoke.
- PR #37 — Durable hypotheses ↔ AgentCoordinator / independent verifier integration. Merge commit `1d50beae2cd0981350a8b5646356f09887951f775da8c9aa0524bbb09eef44ce`; post-merge main CI #53189129843 completed successfully.
- PR #39 — typed reasoning recipe expansion; merge commit `49196cf05e5cd37e3d77fef75ac81b2750a918526db4f8e914c259abf86fa3f3`; post-merge CI #53195706109 success Python 3.11–3.14.
- PR #40 — durable propositional truth-table assignment branches and append-only evidence; squash merge `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35`; post-merge CI #53199675664 success Python 3.11–3.14.

## Продуктовые приоритеты

Канонический документ: [PRIORITIES.md](PRIORITIES.md).

1. P0 — потоковое мышление и фактический рабочий поток на русском языке.
2. P0 — специализированные агенты, кооперация, передача результатов и независимая проверка.
3. P1 — Agent Factory, контролируемое создание и улучшение агентов.
4. P1 — собственное проверяемое reasoning-ядро.
5. P2 — Computer Control как вспомогательное направление.

## Реализовано в main

### Последние изменения после PR #39
- PR #39 расширил четыре typed recipes: уравнения получили domain/declared-variable checks, propositional logic — satisfiable/tautology/entailment и counterexamples, Horn — goals/proof chains, graph — blocked nodes/max cost.
- Push CI #53195290200, PR CI #53195510864 и post-merge main CI #53195706109 завершились success на Python 3.11–3.14.
- Следующий P0 этап: восстановление workflow после STOP/failure, verifier disagreement, malformed evidence и жёсткие бюджеты.

### Reasoning и TUI
- Типизированные задачи и DAG, TaskRuntime, SQLite persistence и DurableEventBus.
- Точная арифметика, уравнения, пропозициональная логика, Horn deduction и graph path search.
- Русский TUI отображает только реальные сохранённые события и статусы; скрытый chain-of-thought не имитируется.
- AgentRuntime публикует события начала, внутренних операций и терминального результата в единый live callback.

### Агенты
- Agent Factory: декларативные спецификации, immutable candidates, validation/regression tests, explicit approval/activation и rollback.
- AgentRuntime исполняет только активные версии через существующий ReasoningEngine.
- AgentCoordinator: workflow до 16 шагов, детерминированная топологическая сортировка, последовательное исполнение, явные handoffs.
- Версии, candidate IDs, spec SHA-256 и capability sets фиксируются в workflow start event.
- `$workflow_ref` передаёт поля результата только от объявленных зависимостей; ограниченные `$meta` references предоставляют проверяемые metadata, включая output SHA-256.
- Workflow может пометить executor `requires_verification: true`; требуется ровно один отдельный verifier step.
- Verifier должен иметь отдельную agent identity/version/candidate и непересекающийся набор capabilities. Downstream шаги обязаны зависеть и от target, и от verifier.
- Coordinator проверяет verdict `passed|failed|inconclusive`, точное совпадение checked output hash, evidence и method ID.
- Independent VerificationRecord и provenance сохраняются durable; только `passed` открывает downstream и выставляет target `verification_independent=true`. Failed/inconclusive/malformed evidence останавливают workflow.
- Capability `math.verify_rational` использует отдельный `fractions.Fraction` oracle для точной проверки рационального результата.
- Agent Planner v0: typed recipe math.evaluate, deterministic candidate selection by capability/contracts/autonomy, Russian live candidate-check stream, durable proposal/approval/rejection/cancellation lifecycle.
- Deterministic reasoning recipe compiler supports equation, propositional logic, Horn deduction and graph path typed inputs; Planner builds an executor → independent verifier DAG and blocks proposals without a compatible pair.
- Durable hypothesis/branch base: `origin.core.hypotheses.HypothesisManager`, immutable read models, legal lifecycle transitions, append-only SQLite events and provenance; Russian stream renders real hypothesis/branch events. PR #37 connects Coordinator to create a hypothesis/verification branch only after a successful executor result requiring independent verification; verifier verdict drives supported/rejected/inconclusive lifecycle transitions with provenance.
- Proposal plan hash включает immutable agent_pins: candidate ID, version, spec SHA-256 и capability IDs. Pins проверяются при approval и перед запуском; AgentCoordinator повторно сверяет их до workflow_started.
- Исполнение proposal возможно только после explicit approval, связанного с тем же plan hash. Missing agents дают recommendation, но автоматически не создаются и не активируются.
- CLI: agents plan, show-plan, approve-plan, reject-plan, cancel-plan, execute-plan, stop; прямой agents coordinate остаётся низкоуровневым явным запуском.
- Independent STOP: CancellationToken и StopController отделены от reasoning/agent callbacks; durable stop request с provenance, идемпотентность, terminal race arbitration, cooperative cancellation через AgentCoordinator → AgentRuntime → ReasoningEngine. Все незапущенные workflow steps получают cancelled events; завершённые outputs сохраняются. Ctrl+C/SIGTERM поддерживаются в TUI, execute-plan и coordinate; TUI-команда stop <workflow_id> и CLI agents stop доступны из отдельного процесса. См. [INDEPENDENT_STOP_V0.md](INDEPENDENT_STOP_V0.md).
- Эталонные спецификации: examples/agents/math-specialist.json, examples/agents/math-verifier.json; запрос: examples/tasks/math-evaluate.json.
- Документация: [AGENT_WORKFLOW_V0.md](AGENT_WORKFLOW_V0.md), [AGENT_PLANNER_V0.md](AGENT_PLANNER_V0.md).

### Skills
- Markdown Skills — недоверенные декларативные документы; authored content не исполняется.
- Есть bounded parsing, policy analysis, candidate/approval/activation lifecycle, durable event/provenance audit.
- PR #22 закрыт 2027-01-01 как superseded: canonical `REQUIRED_SKILL_SECTIONS`, strict `skills validate`, отказ от ASCII control characters/DEL и соответствующие тесты уже находятся в актуальном main. Ветка не переносилась поверх более новой реализации; её CI #53146828397 завершился failure на Python 3.11–3.14.

### Computer Observation
- В main есть read-only desktop detection/adapters и CLI.
- Пользовательская проверка на Kali XFCE/X11 подтвердила нативное соединение и получение 17 оконных записей, но выявила дефекты семантики: технические/служебные окна, неверная видимость части окон, несогласованность active/focused.
- Исправление EWMH client list, focus reconciliation, геометрии и метаданных отложено до выполнения P0/P1 агентных задач.
- Click/keyboard/text input/window mutation и pixel capture остаются disabled_by_policy.
- PR #21 закрыт 2027-01-01 как superseded: актуальный main уже содержит read-only `origin.desktop` adapters, capability reporting, CLI и тесты. Старая ветка дублировала и перезаписывала более новый API; её CI #53148389805 завершился failure на Python 3.11–3.14, включая два macOS degraded-snapshot теста. Отдельные идеи пассивной проверки Wayland Portal можно вернуться оценить после P0/P1.

## Жёсткие ограничения

- Запрещены готовые LLM в runtime, чужие pretrained weights, distillation, imitation learning на ответах готовых моделей и скрытые model APIs.
- Запрещены Gradient Descent и обучение на корпусах.
- Разрешены собственные архитектуры, символические/математические/алгоритмические/поисковые методы и эволюционная оптимизация объяснимых параметров.
- Русский — основной язык пользовательского интерфейса и TUI.
- Root `main.py` — единая точка запуска.
- Markdown, workflow JSON и agent specs — декларативные данные, не исполняемый код.
- Нет несанкционированного shell/root/uinput, автоматического запроса разрешений или обхода consent boundaries.
- Значимые результаты, версии, параметры и решения должны иметь provenance.

## Ранее открытые PR

- PR #21 — закрыт как superseded: функциональность read-only desktop observation уже реализована в актуальном main. Ветка сохранена; отдельные неперенесённые идеи оставлены на будущее после P0/P1.
- PR #22 — закрыт как superseded: strict Skill validation и metadata hardening уже реализованы в актуальном main. Ветка сохранена; уникальные функциональные изменения не требовали отдельного переноса.
- На момент синхронизации (2027-01-01) открытых PR нет. Обе ветки и полная история PR сохранены.

## Следующая задача

Следующий P0 этап после durable truth-table branches — реальные candidate/pruning traces для графового frontier и Horn rule matching, их bounded persistence через HypothesisManager и verifier-linked lifecycle. Текущий рабочий инкремент ведётся в отдельной ветке; статус реализации и проверки указан в [NEXT_TASK.md](NEXT_TASK.md).


## P0 интеграция гипотез с AgentCoordinator (PR #37, merged)

PR #36 добавил durable `HypothesisManager`, типизированные гипотезы/ветви, lifecycle и русский renderer. PR #37 интегрировал этот механизм с реальным жизненным циклом AgentCoordinator; merge commit и текущий проверенный main HEAD: `1d50beae2cd0981350a8b5646356f09887951f775da8c9aa0524bbb09eef44ce`.

- Coordinator создаёт гипотезу и verification branch только после фактического успешного executor result для шага с `requires_verification=true`.
- Гипотеза и ветвь получают стабильные IDs, provenance реального agent execution / reasoning operations и русский durable link event.
- Independent verifier переводит объекты в `supported`, `rejected` или `inconclusive`; workflow failure/STOP до verdict приводит к `inconclusive`, а не к фиктивному подтверждению.
- Replay/recovery согласует durable workflow и hypothesis histories через существующие SQLite/DurableEventBus; отдельный runtime или база не добавлялись.
- PR #37 CI: push #53175551176 и PR #53175554927 — Python 3.11–3.14, 465 unit tests per interpreter и bootstrap/doctor/platform/TUI smoke — success. Post-merge main CI #53189129843 также завершился success.

Не объявлять P0 завершённым: остаются настоящие алгоритмические точки ветвления, branch-level evidence/pruning reasons, расширение recipes (domain restrictions, counterexamples, Horn goals/proof chains, graph bounds), bounded/inconclusive cases и STOP/verifier-disagreement tests.

Текущий проверенный HEAD main: `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35`.


## P0 — durable truth-table branch evidence (PR #40, merged)

PR #40 добавил append-only evidence для каждой сохранённой строки реальной truth table, deterministic branch IDs, provenance executor-а, replay-safe статусы и явную inconclusive ветвь для превышения лимита. Независимый verifier определяет supported/rejected; failed/inconclusive не подтверждают ветви. Main: 1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35. Post-merge workflow #53199675664 завершился success на Python 3.11–3.14.

## Текущий P0 рабочий инкремент — graph/Horn branch evidence

Рабочая ветка: agent/gpt6/p0-graph-horn-branch-evidence-v1, создана от актуального main 1e2f4eb8....

В ветке подготовлены, но ещё не проверены CI:
- Graph solver: bounded trace реальных queued, pruned, stale решений фронтира с кандидатом, incumbent, стоимостью, рёбрами и причиной; независимый аудитор проверяет валидность маршрутов и локальные сравнения.
- Horn solver: bounded trace каждого реального сопоставления premise/fact, включая bindings и классификацию несовпадения; независимый verifier воспроизводит раунды отдельным reference matcher и сверяет точный trace prefix/omitted count.
- AgentCoordinator: durable child branches с provenance executor-а; итоговые статусы связаны с provenance независимого verifier. Неуспешная/неопределённая проверка переводит ветви в inconclusive; при ограничении трассы создаётся отдельная inconclusive-ветвь.
- Русский TUI показывает reason в записи branch evidence.
- Добавлены unit и Planner→executor→verifier integration tests для graph/Horn traces, tamper detection и trace bounds.

Первый commit `4833d606b454c0cecd6293d54eec72f3f732b63aa5388f3a4b1f533dd4f3aa0c` прошёл push CI #53202378445: все четыре Python jobs (3.11–3.14), unit tests, bootstrap, diagnostics, platform detection и TUI smoke завершились success. В текущем hardening-инкременте добавлены STOP после executor completion с inconclusive graph/Horn branches и replay без дубликатов evidence; reconciliation теперь fail-closed при malformed executor SHA, дублирующих verifier terminal events, несовпадающем checked hash, malformed verdict/evidence или отсутствии verifier provenance. Эти новые изменения ещё требуют CI; P0 не закрывать до покрытия остальных бюджетов и восстановления SQLite/DurableEventBus.


## Текущий P0 инкремент — durable graph/Horn recovery

- Рабочая ветка: agent/gpt6/p0-graph-horn-branch-evidence-v1.
- Commit 427576bd400b80f63a281327c62751b2ce03b1d17dc89376898c6cd2c42f3412 прошёл CI #53207179686: Python 3.11–3.14, unit tests, bootstrap, diagnostics, runtime platform detection и TUI smoke — success.
- Исправлен порядок чтения durable verifier verdict перед проверкой verification_status; negative fixtures используют SQLite event row API и штатные deterministic hypothesis/branch IDs.
- Следующий инкремент добавляет SQLite close/reopen/reconciliation для graph/Horn evidence и fail-closed contradictory terminal verifier history; до отдельного CI эти изменения не считаются проверенными.
- Оставшиеся P0 проверки: fault injection посреди reconciliation, missing provenance, malformed trace/artifact hashes, budgets/limit exhaustion, failure/cancellation recovery.


## P0 hardening — durable graph/Horn recovery (2027-01-01)

- Commit \`d1de17881a16ce8bc0b53f69ed01e9abd2a0b6e68fa96a1ee4b53d2b4e49f085\` прошёл CI #53207931712 на Python 3.11–3.14, включая unit tests/bootstrap/diagnostics/platform/TUI smoke.
- Подтверждены SQLite close/reopen, integrity/FK checks, повторная reconciliation без новых evidence IDs и fail-closed contradictory verifier history.
- Следующий implementation increment усиливает проверку artifact SHA-256 и тестирует partial reconciliation retry, missing verifier provenance и malformed graph/Horn traces; CI ещё ожидается.
- P0 остаётся открытым: budgets/limit exhaustion, failure/cancellation recovery и полный fault-injection coverage не закрыты.


- CI #53208766667: failure во всех четырёх matrix jobs из-за одного тестового TypeError (mappingproxy is not JSON serializable) в malformed Horn trace test. Production path не затронут этим traceback; исправление encoder подготовлено, повторный CI ожидается.


## 2027-01-02 — Незавершённый P0 Graph/Horn hardening increment

- Последний проверенный `main` остаётся `1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35`; текущая работа изолирована в `agent/gpt6/p0-graph-horn-branch-evidence-v1`.
- Commit `f4013aa2f348e02c0f6445ba9e970ad3a79604eae26caeb967d8a8b32eb03ca9` прошёл CI #53210863601 на Python 3.11–3.14 и все обязательные bootstrap/diagnostics/platform/TUI checks.
- Следующий commit добавляет defensive byte-budget validation durable Graph/Horn traces, integration coverage для 128-record prefix + inconclusive overflow branch, max_expansions limit test и file-backed SQLite cancellation restart/replay test. Этот commit ещё не подтверждён CI.
- P0 остаётся открытым: необходимы проверки mid-flight process recovery, failure/operation-budget paths, aggregate byte overflow и полный регрессионный CI.

### P0 trace/replay CI correction (2027-01-02)

- CI #53276962879 выявил только fixture configuration issue в двух подслучаях нового теста: 500000-byte limits против AgentFactory maximum 65536 bytes.
- Fixture скорректирована; production Agent Factory limits не изменяются. Исправленный commit ожидает полного CI; branch P0 остаётся незавершённым.

### P0 trace-limit fixture refinement (2027-01-02)

- CI #53277196824: Graph/Horn integration tests дошли до execution, но получили FAILED. Fixture уменьшена с 140 до 129 решений и упрощена для исключения ненужного output-budget pressure; AgentFactory limits сохранены.
- Assertion дополнена диагностикой workflow/step errors. Исправление ожидает CI.


### P0 trace-limit CI follow-up (2027-01-02)

- CI #53277536221 выявил две fixture/boundary ошибки: Graph 128-record artifact достигал Agent Factory validation complexity cap 2048; Horn artifact превышал 65 536-byte executor output budget из-за повторного хранения большого набора исходных фактов.
- В текущем исправлении конечный JSON contract validation cap установлен в 4096 узлов при сохранении глубины 16 и прежних input/output byte budgets. Добавлен regression test на превышение нового cap.
- Horn integration scenario уплотнён до одного факта и 129 несовпадающих правил, что сохраняет число реальных matcher attempts без дублирования fact records.
- Новый commit ещё не прошёл CI. Не считать Graph/Horn 128-record trace, durable cancellation replay или P0 завершёнными до полного matrix success.


- CI #53278161490 завершился failure в двух trace-limit подслучаях: конечный validation cap 4096 узлов оставался ниже размера штатных 128-record Graph/Horn outputs. Новый follow-up увеличивает только этот cap до 8192 и усиливает отрицательный тест на 8193 узла. Другие byte/depth/trace budgets без изменений; новый CI ещё не подтверждён.


- CI #53278454908: Graph trace-limit сценарий прошёл; остался один Horn subtest, где verifier input превысил штатные 65 536 bytes. Fixture уплотнена до 9 минимальных фактов × 16 premises одного правила = 144 реальных mismatch attempts. Ожидаемые canonical JSON размеры ~46.4 KiB executor output и ~47.4 KiB verifier input; runtime byte budgets сохранены. Новый CI ещё не выполнен.


- CI #53278769778: Graph trace-limit case прошёл; Horn case не прошёл assertion из-за неудачной fixture семантики (9 attempts вместо ожидаемых 128). Следующий тестовый инкремент формирует реальное branching сопоставление 9 фактов через p(?x), p(?y), q(?x), ожидая 819 attempts, 128 detail rows и omissions; проверяет совпадение metrics/trace totals. Полный CI необходим.


### P0 — atomic durable trace validation

- CI #53279047360 прошёл на Python 3.11–3.14 вместе с unit tests, bootstrap, diagnostics, platform detection и TUI smoke; Graph/Horn truncation and cancellation replay включены в этот проверенный commit.
- Следующий hardening preflights the complete durable trace before branch mutations, enforcing <=4 KiB/record, <=64 KiB aggregate and contiguous sequences. Negative corruption test asserts that aggregate overflow creates no partial evidence or status changes. Этот инкремент ещё ожидает CI.


- CI #53279448429: новая atomic trace preflight логика компиляционно прошла, но integration tests выявили 13 ошибок running → running из-за устаревающего branch snapshot. Coordinator теперь перечитывает актуальный durable status перед переходом и не повторяет переход для running/inconclusive; неожиданные состояния fail-closed. Изменение ожидает CI.


- CI #53279695018: stale status refresh исправил повторный running transition, но ранняя проверка ошибочно отклоняла уже terminal supported branches при обычном replay. Новый follow-up сохраняет refresh и переносит оценку terminal status на существующую проверку после evidence append относительно ожидаемого verifier verdict; status drift остаётся fail-closed.


- CI #53279805429: один preflight-local sequence не переинициализировался в loop создания branches; все 128 решений сворачивались в одну ветвь и конфликтовали по terminal statuses. Добавлен per-row sequence assignment и проверка 128 уникальных branch IDs. Предыдущая stale-snapshot гипотеза была неполной; новый CI обязателен.


### P0 — process crash and multi-stage durable recovery (2027-01-02)

- Branch agent/gpt6/p0-graph-horn-branch-evidence-v1, commit 33e85347ed899640521edb97f4410d3f02429c282b26089e647eee2d73c1617d прошёл CI #53282019316 на Python 3.11–3.14; Python 3.14 подтвердил 493/493 tests. Все matrix jobs также прошли bootstrap, diagnostics, runtime platform detection и TUI smoke.
- Исправление hash-corruption regression fixture не меняло production coordinator.
- Новый test-increment добавляет SystemExit crash injection на executor/verifier handoff и при частичной durable Graph/Horn evidence reconciliation, с несколькими SQLite restarts и replay. Он pending CI; P0 не закрыт.


### P0 — coordinator verifier rejection and output-budget failure paths (2027-01-02)

- CI #53282701762 подтвердил process-interruption recovery: Python 3.11–3.14 success; Python 3.14 494/494 tests. New SystemExit crash injection test прошёл для Graph и Horn на executor/verifier handoff и частичной durable evidence записи, с SQLite restart/replay.
- Следующий pending increment проверяет Graph verifier rejection of hash-consistent forged cost (FAILED workflow, inconclusive branches) и real AgentRuntime output-byte exhaustion before verifier start. P0 не закрыт; необходим следующий полный CI.

## 2027-01-02 — P0 mid-execution cancellation test (CI pending)

На рабочей ветке добавлен тест STOP внутри AgentRuntime сразу после успешной reasoning operation, уже записанной в SQLite. Ожидается CANCELLED workflow без verifier launch/completion; после SQLite restart terminal replay не должен повторно выполнять работу или менять operation IDs/status/result hashes. Новый тест ещё не подтверждён CI. Последний подтверждённый commit — fc06b348; CI #53284101214 success, 496/496 на Python 3.14 и вся matrix 3.11–3.14 зелёная. Следующий приоритет — coordinator-level operation budget exhaustion.

## CI follow-up — #53284833446

Новый STOP test не прошёл во всех четырёх Python jobs из-за тестового фильтра по универсальному event_type, которого capability-specific operation events не используют. Остальные 496 тестов прошли. Тест теперь ловит успешную operation по payload operation_status=succeeded. Production code не менялся; исправление ожидает CI.

## 2027-01-02 — Текущий рабочий инкремент P0 operation budgets

Рабочая ветка: agent/gpt6/p0-graph-horn-branch-evidence-v1.

Последний проверенный commit до инкремента: cf25872dc16b5b1507c20f2b8722dde4570415048cb2867143e1810ff0d7b0c6; CI #53285154234 успешно прошёл на Python 3.11–3.14, включая unit tests, bootstrap, diagnostics, platform detection и TUI smoke.

Новый инкремент добавляет независимую проверку AgentRuntime max_operations, Coordinator per-step budget preflight и суммарный workflow cap 64 reasoning operations. Добавлены прямые runtime и coordinator regression tests. Текущий набор изменений ожидает полного CI; main не изменяется, PR/merge не создаются.


## 2027-01-02 — P0 failed-workflow SQLite replay (CI pending)

Рабочая ветка: agent/gpt6/p0-graph-horn-branch-evidence-v1.

База: commit 7b023a7e (CI #53285973727 — success на Python 3.11–3.14; все unit/bootstrap/diagnostics/platform/TUI checks зелёные).

Следующий regression increment расширяет end-to-end Graph output-budget failure case: reasoning operations уже durable и succeeded, но итоговый output отклонён Agent Spec. После file-backed SQLite restart повторный вызов должен восстановить terminal FAILED как duplicate, не создавая новых operation IDs, workflow/execution events и не меняя result hashes. Производственный код и лимиты не менялись. Тест ожидает CI; P0 остаётся открытым.


### Test placement correction — output-budget FAILED replay (CI pending)

При review diff replay assertions были найдены в соседнем verifier-disagreement test из-за повторяющегося якоря; исправлено расположение блока внутри output-budget recovery test. Production code не изменялся. Commit и полный CI pending.


## 2027-01-02 — P0 verifier-disagreement terminal recovery (CI pending)

После успешного CI #53286378025 для output-budget FAILED replay добавлен следующий regression test: независимый Graph verifier отклоняет structurally-valid, hash-consistent, но математически ложную стоимость маршрута. Workflow FAILED, child branches inconclusive. После SQLite restart новый Planner обязан восстановить тот же terminal FAILED без повторного executor/verifier execution, изменения OperationRecords, event/evidence IDs или branch statuses. Новый инкремент CI pending; main не изменяется, PR/merge не создаются.


### CI repair — verifier failed step is expected after negative verdict (CI pending)

CI #53286741131: новый recovery test неверно ожидал verifier workflow-step status succeeded. Runtime invocation может успешно вычислить verdict, но coordinator помечает verifier step failed, если verdict равен failed. Assertion исправлен на failed и проверяет диагностическую причину. Production behavior не менялся; повторный полный CI обязателен.


### CI repair — HypothesisBranch status is a string (CI pending)

CI #53286886153: Python 3.11–3.14 all failed only on the new verifier-disagreement replay case. HypothesisBranch.status is already a string, not an enum; both branch snapshot expressions now store item.status directly. OperationRecord.status remains an enum. Production behavior unchanged; rerun full matrix is required.

## 2027-01-02 — P0 AgentRuntime reasoning failure replay (CI pending)

CI #53289673803 подтвердил commit `726d010a`: все jobs Python 3.11–3.14 успешно прошли unit tests, bootstrap, diagnostics, runtime platform detection и TUI smoke.

Следующий инкремент добавляет реальную ошибку вычисления `1/0` внутри ReasoningEngine: durable `reasoning.operation_failed` и `agent.execution_failed`, terminal workflow FAILED до verifier launch. После SQLite restart новые Store/Factory/Planner должны вернуть тот же FAILED как duplicate без изменения operation IDs/status/result_hash и event IDs. Production code и budgets не меняются. Полный CI pending; main не затронута, PR/merge не создаются.

## 2027-01-02 — CI repair: AgentRuntime execution failure test

CI #53292717873 выявил неверный сценарий fault injection: `1/0` блокировался planner preflight. Тест теперь использует валидный запрос `2+2`, а fault injection выполняется только во время approved execution на границе dispatch ReasoningEngine. Proposal и approval проходят штатно; ошибка возникает внутри capability execution и должна быть сохранена как failed OperationRecord/event. Проверка FAILED replay после SQLite restart сохраняется. Исправление ожидает полного CI Python 3.11–3.14; P0 не закрыт.

### CI repair — restore agent fixtures after SQLite replacement (2027-01-02)

CI #53293107089 выявил, что execution-failure test закрывал `:memory:` Store, создавал новую file-backed SQLite и новый AgentFactory, но не переносил/не активировал в новой БД executor и verifier. Поэтому Planner корректно возвращал BLOCKED. Тест теперь повторно создаёт и активирует оба fixture-агента после открытия новой БД, сохраняя исходный сценарий approved execution-time fault injection и durable FAILED replay. Production code и budgets не меняются; требуется полный CI Python 3.11–3.14. P0 остаётся открытым.


### P0 STOP terminal-failure boundary coverage (2027-01-02)

Расширен StopController regression test: поздний STOP должен отклоняться не только после `agent.workflow_completed`, но и после durable `agent.workflow_failed`. Это дополняет проверку идемпотентного STOP и защищает terminal ordering от переопределения уже зафиксированного failure. Это проверка отказа после terminal commit, не полноценный конкурентный stress test; production code не менялся. Полный CI Python 3.11–3.14 обязателен; P0 остаётся открытым.

### P0 STOP vs terminal workflow failure race (2027-01-02)

Добавлен coordinator-level deterministic race regression: callback получает уже durable `agent.workflow_step_failed`, запрашивает внешний STOP до входа в `_finish_failed` и его terminal transaction. Ожидается, что STOP выигрывает: workflow получает ровно один `agent.workflow_cancelled`, а `agent.workflow_failed` не публикуется. Это проверяет ordering на реальной границе coordinator/event bus; это не многопоточный stress test и не заменяет отдельную SQLite concurrency проверку. Production code не менялся. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.


## 2027-01-02 — Concurrent durable STOP request coverage

Добавлен threaded тест с двумя независимыми SQLiteStore connections: конкурентные STOP requests одного workflow должны сериализоваться в одну durable запись с одним event ID и provenance; второй запрос возвращает duplicate. Проверяются SQLite integrity и foreign keys. Это реальная межсоединительная конкуренция для идемпотентности STOP, но не конкурентная гонка STOP против terminal commit. Production code не менялся; полный CI Python 3.11–3.14 ожидается.


## 2027-01-02 — STOP versus terminal commit across SQLite connections

Добавлен реальный threaded coordinator test: пока workflow удерживает write transaction перед `agent.workflow_completed`, отдельное SQLite-соединение пытается записать STOP. SQLite сериализует commit: terminal success выигрывает, STOP отклоняется с terminal_event_type. Проверяются отсутствие STOP event, единственный terminal event и SQLite integrity/foreign keys. Это дополняет STOP-before-terminal deterministic ordering test и конкурентную идемпотентность запросов STOP. Production code не менялся; полный CI Python 3.11–3.14 обязателен.


### CI repair — shared approved-workflow fixture for cross-connection STOP race (2027-01-02)

CI #53296027205 завершился failure на Python 3.11–3.14 из-за ошибки тестовой организации: новый cross-connection test вызывал `self._prepared()` из `StopControllerTests`, хотя fixture method находился в другом TestCase. Подготовка approved workflow вынесена в общий module-level helper и используется обоими test classes. Сценарий гонки, assertions и production code не менялись. Требуется повторный полный CI Python 3.11–3.14; P0 остаётся открытым.


### P0 — terminal failure versus concurrent STOP across SQLite connections (2027-01-02)

Добавлен threaded coordinator regression с file-backed SQLite и двумя независимыми SQLiteStore connections. Terminal `agent.workflow_failed` transaction удерживает write lock, пока отдельный поток запрашивает STOP. Ожидается, что terminal failure фиксируется первым, а поздний STOP отклоняется с `terminal_event_type=agent.workflow_failed`; проверяются единственный terminal event, отсутствие STOP event, SQLite integrity и foreign keys. Это симметрично проверке terminal success против позднего STOP и дополняет сценарий STOP, выигрывающего до terminal failure. Production code не менялся; требуется полный CI Python 3.11–3.14.

## 2027-01-02 — STOP commit-ordering matrix hardening (CI pending)

- Усилены terminal-success и terminal-failure cross-connection tests: trace callback второго SQLite connection подтверждает достижение BEGIN IMMEDIATE при удерживаемом terminal write lock; тест проверяет, что STOP future не завершился до release.
- Добавлен STOP-wins-before-terminal-failure regression с отдельным SQLiteStore connection; durable STOP фиксируется после step failure и до terminal failure, workflow обязан завершиться CANCELLED.
- Обновлён контрактный документ с матрицей обеих сторон commit ordering для success и failure.
- Production code не менялся. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

## 2027-01-02 — STOP-wins terminal success cross-connection (CI pending)

- Добавлен недостающий STOP-wins-before-terminal-success тест с независимым SQLiteStore connection: STOP фиксируется после verifier step completion и до terminal success; ожидается CANCELLED без workflow_completed.
- Исправлено описание матрицы: теперь все четыре направления success/failure действительно покрыты независимыми соединениями.
- Production code не менялся. CI обязателен; P0 остаётся открытым.

## STOP/reconciliation recovery — 2027-01-02

Добавлен отдельный Graph/Horn fault-injection сценарий: STOP фиксируется после первой durable branch-evidence записи, затем моделируется прерывание процесса; после SQLite restart workflow должен восстановиться как CANCELLED с idempotent completion уже подтверждённой evidence reconciliation. Проверка ожидает CI Python 3.11–3.14; P0 остаётся открытым.

### CI repair — STOP during partial Graph/Horn reconciliation (2027-01-02)

CI #53298487235 выявил неверную точку fault injection: coordinator сначала сохраняет algorithmic evidence с verdict=pending сразу после executor completion, ещё до запуска verifier. Поэтому первый вызов record_branch_evidence не мог сопровождаться durable verifier event. Тест исправлен: он пропускает pending phase и имитирует STOP только после появления durable independent verifier event, на первом последующем reconciliation evidence row. Это сохраняет реальную границу «verdict уже durable, reconciliation ещё не завершена». Production code не менялся; требуется повторный полный CI Python 3.11–3.14.

### CI repair — distinguish durable algorithmic evidence from partial verdict reconciliation (2027-01-02)

CI #53299061459 подтвердил, что fault injection теперь попадает после durable verifier verdict, но тест ошибочно ожидал одну evidence-запись. Все Graph/Horn evidence rows закономерно сохраняются заранее при executor completion с verdict=pending; независимая проверка затем меняет lifecycle ветвей. Тест теперь проверяет полный неизменный набор evidence/trace rows и ровно одну уже переведённую в supported/pruned ветвь при остальных running. Это фиксирует частичную reconciliation по состояниям ветвей, а не по количеству уже durable algorithmic evidence. Production code не менялся; требуется повторный полный CI Python 3.11–3.14.

## Текущая проверка рабочей ветки (2027-01-02)

- Commit `50c9b745...` / CI #53299430753: все четыре Python matrix завершились failure на одном regression test `test_stop_during_partial_graph_horn_reconciliation_recovers_after_sqlite_restart`; причина — неверное ожидание одного уже terminal branch после fault injection между evidence append и branch status transition.
- Исправление в следующем commit уточняет ожидаемое состояние crash-window: durable evidence уже записано, все branch lifecycle statuses ещё `running`; SQLite restart должен завершить reconciliation идемпотентно. Production code не менялся.
- P0 не объявляется завершённым до зелёного CI и выполнения всех acceptance criteria.

## Подтверждение CI и текущий increment (2027-01-02)

- CI #53300034676 / commit `5fc7cdb0...` завершился success на Python 3.11–3.14; все unit, bootstrap, diagnostics, platform detection и TUI smoke jobs прошли.
- STOP во время частичной Graph/Horn reconciliation после исправления crash-window проверен зелёным CI.
- Следующий test-only increment проверяет end-to-end fail-closed поведение при исчерпании Graph expansion и Horn match budgets: workflow FAILED, verifier не запускается.
- P0 остаётся открытым до полного покрытия acceptance criteria и зелёного CI каждого increment.


## CI repair — Graph/Horn budget failure evidence (2027-01-02)

CI #53300682723 выявил ошибку только в новом тесте: `result.error` содержит обобщённый `ReasoningExecutionError`, а точная причина ограничения сохраняется в durable `reasoning.operation_failed` event. Assertion перенесён на `payload.error` task event log. Fail-closed assertions остаются без изменений; production code и runtime budgets не менялись. Требуется повторный полный CI Python 3.11–3.14; P0 остаётся открытым.


## CI repair — coordinator executor failure event (2027-01-02)

CI #53301230022 показал, что AgentCoordinator фиксирует сбой шага как `agent.workflow_step_failed`, а не `agent.execution_failed`. Тест теперь проверяет фактическое durable workflow event с executor `agent_id` и `role`. Production code не менялся; полный CI Python 3.11–3.14 обязателен; P0 остаётся открытым.


## P0 — Horn verifier disagreement recovery (2027-01-02)

Добавлен integration regression на ложную `metrics.final_fact_count` в structurally-valid Horn artifact с корректным AgentRuntime output hash. Независимый Horn verifier обязан завершить workflow FAILED, сохранить Horn branches как inconclusive и обеспечить идентичный terminal replay после SQLite restart без дубликатов operation/execution/workflow/evidence IDs. Проверяются SQLite integrity и foreign keys. Production code не менялся; CI Python 3.11–3.14 обязателен; P0 остаётся открытым.


## P0 — symmetric Graph/Horn trace corruption matrix (2027-01-02)

Negative integration coverage expanded to Graph and Horn x (stale output SHA-256 after trace tampering, malformed trace with recomputed executor/verifier hashes). Each case asserts fail-closed reconciliation with unchanged branch-status snapshots and durable evidence IDs. Test/documentation-only change; full Python 3.11–3.14 CI pending. P0 remains open.


## 2027-01-02 — Graph/Horn algorithmic budget failure replay

- Расширен coordinator-level тест исчерпания Graph `max_expansions` и Horn `max_rule_matches`: каждый сценарий теперь использует file-backed SQLite и после durable FAILED выполняет close/reopen с новым Store/Factory/Planner.
- Replay обязан вернуть тот же terminal FAILED как duplicate; task/execution/workflow event IDs и OperationRecord IDs/status/result_hash не меняются; verifier не запускается повторно и не появляется; SQLite integrity и foreign-key checks остаются чистыми.
- Изменение тестовое и документационное; production code и лимиты не меняются. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.


## 2027-01-02 — Horn trace byte-budget symmetry

- Добавлены отдельные negative cases для Horn `rule_match_trace`: одна запись больше 4 KiB и суммарный trace больше 64 KiB при каждой записи меньше 4 KiB.
- В обоих случаях executor output и verifier checked hash согласованно пересчитываются, чтобы тест дошёл именно до byte-budget validator; затем проверяется fail-closed отказ без изменения durable evidence IDs и branch lifecycle snapshots.
- Дополняет существующие Graph byte-budget cases и проверяет одинаковую защиту двух семейств trace. Изменение тестовое/документационное; production code не меняется. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.
