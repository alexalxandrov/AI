# Следующая задача ORIGIN

## P0 — Graph/Horn Algorithmic Branch Evidence v1 и проверка восстановления

### Проверенная база

- Main HEAD: 1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35.
- PR #40 с durable truth-table assignment branches влит; post-merge Actions #53199675664 завершился success на Python 3.11–3.14.
- P0 архитектурные правила: AGENTS.md, docs/CONSTITUTION.md, docs/PRIORITIES.md, docs/DECISIONS.md.

### Текущий инкремент

### Последние подтверждённые проверки CI (2027-01-02)

- CI #53318589509 (run #910), commit `0af15520c61b5a1f8de7a62024a2e4e20c545202bdfbd6a7ffd0ee7d62f43626`: success на Python 3.11–3.14. Подтверждён fail-closed preflight семантики Graph/Horn до первой записи branch/evidence.
- CI #53319465467 (run #911), commit `f6dd94a2a489c07a229bdcc82c13f3038afe86644a562f8187910c6ce5421742`: success на Python 3.11–3.14. Общая bounded trace validation вынесена в `_validated_algorithmic_trace` и используется при replay и перед записью evidence.
- CI #53321094260 (run #912), commit `dff7f0868261e02c9fa64b7d14b685b17def350340209c65eddae44de9f04742`: failure на Python 3.11–3.14. Все четыре job завершились одной ошибкой тестовой обвязки: `AgentPlannerRecipeVerifierTests` не имеет helper `request()`; production traceback не выявлен. Исправление теста переведено на существующий Graph recipe fixture; повторный полный CI обязателен.

### Следующий P0 increment — fail-closed workflow terminal history

Replay и STOP должны принимать только одну durable terminal workflow запись из множества `agent.workflow_completed`, `agent.workflow_failed`, `agent.workflow_cancelled`. Несколько terminal events — повреждённая история: не выбирать последнее событие, не выполнять reconciliation и не добавлять новые evidence/provenance. Проверить и прямой replay через AgentCoordinator, и StopController.request_stop; отдельно проверить commit-time guard в terminal success/failure/cancelled paths против конкурентного terminal event. Полный CI Python 3.11–3.14 обязателен. P0 остаётся открытым.

### Последняя проверка STOP/reconciliation

CI #53299430753 выявил ошибочное ожидание теста: `record_branch_evidence` сначала фиксирует durable evidence, а переход ветви в `supported`/`pruned` выполняется следующим вызовом `transition_branch`. Fault injection после первого evidence append, следовательно, корректно оставляет все проверяемые ветви в `running`. Тест скорректирован: он теперь проверяет именно crash-window между durable evidence append и lifecycle transition, затем проверяет идемпотентное восстановление после SQLite restart. Production code не менялся; CI #53299430753 — failure на всех четырёх Python matrix только из-за этого assertion.


Рабочая ветка: agent/gpt6/p0-graph-horn-branch-evidence-v1, создана от main выше.

Реализация на commit `4833d606b454c0cecd6293d54eec72f3f732b63aa5388f3a4b1f533dd4f3aa0c` прошла push CI #53202378445 (success): Python 3.11–3.14, unit tests, bootstrap, diagnostics, platform detection и TUI smoke. Дополнительные изменения hardening ниже ожидают отдельного CI run.

Реализовано:
1. **Graph frontier trace**
   - Записывать только реальные queued, pruned и stale решения heap frontier.
   - Каждый trace record содержит sequence, candidate walk/edges/cost, optional incumbent walk/edges/cost и reason.
   - Independent auditor проверяет каждый candidate/incumbent path по исходному графу, стоимость по ребрам, relation между tuple ключами маршрутов и общий shortest path certificate.
2. **Horn rule-match trace**
   - Для каждой фактической пары premise/fact записывать round, rule, premise index, pattern, candidate fact ID/atom, bindings before/after, matched flag и mismatch reason.
   - Independent verifier отдельно воспроизводит deterministic fixed-point rounds собственным reference unifier и сравнивает trace prefix, total count и omitted count.
3. **Durable branches**
   - Graph: queued → supported, pruned/stale → pruned только после verifier passed.
   - Horn: matched → supported, no match → pruned только после verifier passed.
   - Если verifier failed/inconclusive или workflow остановлен до verdict — child branches inconclusive.
   - Каждая ветвь привязана к verification root, executor operation/execution provenance и при terminal transition — к независимому verifier provenance.
4. **Bounds**
   - До 128 подробных записей, до 4 KiB на запись, до 64 KiB суммарно для каждой family trace.
   - После первого превышения запись новых detail прекращается, алгоритм продолжает подсчитывать решения; total/omitted counters обязаны совпадать.
   - Omitted decisions создают отдельную inconclusive trace-limit ветвь.

### Проверка текущего инкремента

До PR:
- Проверить unit tests tests/test_graph_path.py, tests/test_deduction.py, tests/test_reasoning_recipes.py.
- Проверить integration tests/test_agent_planner.py: отдельные executor/verifier identities, реальные graph/Horn child branches, supported/pruned lifecycle, evidence и provenance. Дополнительно проверить STOP после executor completion и replay reconciliation.
- Добавить/проверить отрицательные случаи forged trace, malformed trace, trace overflow, verifier disagreement, STOP до verdict, replay после inconclusive и terminal-status mismatch.
- Проверить, что все существующие deterministic outputs, metrics, exact paths, derivation order и recipe artifacts не регрессировали.
- Не считать локально не запущенные тесты пройденными. После push при queued/in_progress GitHub Actions немедленно остановиться, передать ссылку и ждать пользователя.

### Остаток P0 после этого инкремента

1. Расширить STOP tests на все handoffs, включая прерывание reconciliation посередине записи durable evidence и рестарт SQLite.
2. Проверить restart/replay: повторная доставка тех же событий не создаёт дубликатов evidence; contradictory terminal states fail-closed.
3. Дополнить negative tests verifier disagreement, malformed graph/Horn trace payloads, missing provenance и неверные artifact/output SHA-256; никакой такой результат не может стать supported.
4. Проверить жёсткие expansion/match/operation/byte budgets и корректное inconclusive при исчерпании лимитов.
5. Протестировать workflow failure/cancellation и восстановление существующей SQLite/DurableEventBus истории.
6. Продолжать расширять reasoning только по P0/P1 приоритетам. Computer Control остаётся P2.

### Правила Git/Actions

- Каждый новый инкремент начинать от актуального main в ветке agent/<agent-id>/<task-slug>.
- Проверять исходники и тесты; документы не заменяют код.
- Не force push. Не коммитить напрямую в main.
- Сначала полный CI на Python 3.11–3.14 и остальные обязательные bootstrap/diagnostics/platform/TUI checks.
- Создавать PR после успешного branch CI. Не сливать собственный PR без явного указания пользователя или принятой проектной политики.
- После существенного инкремента актуализировать PROJECT_STATE.md, WORK_LOG.md, NEXT_TASK.md; HANDOFF.md — если изменился handoff.
- Не объявлять P0 завершённым, пока весь список acceptance criteria не реализован и не проверен зелёным CI.


### STOP commit-ordering matrix (2027-01-02)

После CI #53297306551 все четыре направления STOP vs terminal success/failure покрыты regressions с независимыми SQLite connections. Terminal-wins тесты усилены SQLite trace callback: второй connection должен дойти до BEGIN IMMEDIATE, пока terminal transaction удерживает write lock; перед release проверяется, что STOP ещё не завершился. Добавлен STOP-wins-before-terminal-failure сценарий через отдельный connection. Новый инкремент ожидает полного CI Python 3.11–3.14; P0 остаётся открытым.

### Следующий P0 hardening increment (2027-01-01)
Проверить durable verifier/executor history на duplicate executor completion, plan hash, verdict/status mismatch, deterministic hypothesis/branch identity и повторное использование executor agent identity. Реализация внесена в отдельную ветку; дождаться CI Python 3.11–3.14. Затем продолжить проверку verifier provenance payload, SQLite reopen/replay, cancellation/budget recovery и disagreement cases. Не закрывать P0 до подтверждения всей цепочки.


### CI failure follow-up — verifier history (2027-01-01)

CI #53206710727 выявил:
- чтение verdict после вычисления expected verification status (UnboundLocalError на replay/failure/cancellation);
- тесты corruption использовали отсутствующий SQLiteStore.replace_event;
- test fixture генерировал hypothesis/branch IDs не по контракту AgentCoordinator.

Исправление: verdict извлекается до проверки status; negative tests обновляют serialized event row в SQLite транзакции; fixture использует AgentCoordinator._hypothesis_ids. Следующий шаг — дождаться полного CI Python 3.11–3.14. До зелёного CI этот hardening не считается проверенным.


### Следующий P0 increment — SQLite restart/replay (2027-01-01)

Предыдущий hardening commit 427576bd400b80f63a281327c62751b2ce03b1d17dc89376898c6cd2c42f3412 прошёл CI #53207179686 на Python 3.11–3.14 со всеми обязательными checks.

Добавлены в следующем инкременте (CI pending):
- file-backed graph/Horn workflow, SQLite close/reopen с новым Store/Factory/Planner;
- integrity_check и foreign_key_check после restart;
- двойная reconciliation после restart без новых evidence IDs/дубликатов и без изменения branch statuses;
- fail-closed test на contradictory terminal verifier events.

Следующий инкремент добавляет fault injection при частичной graph reconciliation с повторным запуском без дублирования evidence, negative test на missing verifier provenance, проверку output SHA-256 против сохранённого executor artifact и malformed Horn trace payload. После CI продолжить отдельные проверки budgets/limit exhaustion и failure/cancellation recovery. Не закрывать P0 до полного покрытия.


### P0 hardening — partial reconciliation and artifact integrity (2027-01-01)

Предыдущий commit \`d1de17881a16ce8bc0b53f69ed01e9abd2a0b6e68fa96a1ee4b53d2b4e49f085\` прошёл CI #53207931712 на Python 3.11–3.14.

Новый инкремент:
- reconciliation сверяет SHA-256 executor output с фактическим сохранённым output перед записью graph/Horn evidence;
- fault injection после частичной записи graph evidence проверяет безопасный retry без новых evidence IDs;
- missing verifier provenance обязан останавливать reconciliation;
- повреждённый graph artifact hash и malformed Horn match trace обязаны fail-closed.

До CI эти изменения считаются implementation pending CI. Следующий этап — budgets/limit exhaustion и failure/cancellation recovery.


### CI repair — mappingproxy in malformed Horn trace test (2027-01-01)

CI #53208766667 завершился failure из-за тестового JSON encoder: immutable nested mappings (mappingproxy) не сериализуются стандартным json.dumps. Исправлен encoder в тесте. Повторный CI обязателен; P0 остаётся открытым.


### P0 increment — durable trace byte limits and cancellation replay (2027-01-02)

Изменения подготовлены в текущей ветке поверх f4013aa2f348e02c0f6445ba9e970ad3a79604eae26caeb967d8a8b32eb03ca9:
- Coordinator повторно проверяет durable Graph/Horn trace: ≤4 KiB на запись и ≤64 KiB на family trace; нарушение fail-closed.
- Integration tests создают усечённые Graph/Horn traces (140 решений): 128 сохранённых ветвей с terminal statuses после verifier и отдельная inconclusive limit branch.
- Добавлена проверка Graph max_expansions.
- Cancellation replay проверяется через закрытие и повторное открытие file-backed SQLite и повторный вызов planner; ожидаются прежний CANCELLED terminal, duplicate result и отсутствие новых evidence IDs/status drift.

Новый инкремент требует CI. Остаток после него:
1. Подтвердить CI и при ошибках исправить код/тесты.
2. Проверить aggregate trace byte overflow и попытки повреждения больших durable payloads.
3. Добавить process-interruption recovery между завершением executor и verifier, включая restart/replay.
4. Расширить end-to-end checks failure, operation/input/output budgets, graph expansion и Horn match exhaustion; ни один limit/failure path не должен приводить к supported без независимого passed.
5. Продолжить STOP/reconciliation fault injection после SQLite restart и закрыть все P0 acceptance criteria только после полного зелёного CI.

### CI failure follow-up — Agent Factory test budget contract (2027-01-02)

CI #53276962879 завершился failure во всех четырёх Python jobs до запуска новых сценариев: integration fixture превышала предельные 65 536 bytes на input/output, зафиксированные AgentFactory spec validator. Исправление: убрать незаконное увеличение тестовых бюджетов и оставить fixture в штатном диапазоне. Production limits не расширяются. Следующий CI должен подтвердить фактический размер graph/Horn outputs и прохождение restart/replay tests.

### CI failure follow-up — isolate trace limit from workflow output budgets (2027-01-02)

CI #53277196824 показал, что новые Graph/Horn integration cases завершаются FAILED при исходной 140-item fixture. Fixture изменена: ровно 129 реальных решений (на одно больше detail cap), короткие graph identifiers, Horn no-match case без derivations. Assertion показывает workflow/step errors. Production budgets не менялись. Нужен повторный CI; если failure сохранится, использовать конкретную диагностическую ошибку вместо предположений.


### CI follow-up — Agent Factory validation budget for bounded traces (2027-01-02)

CI #53277536221 завершился failure только в двух подслучаях trace-limit integration test:
- Graph: 128 trace entries упирались в общий 2048-node JSON contract validation cap до проверки durable branches.
- Horn: fixture превышала output budget 65 536 bytes из-за дублирования 129 initial facts в initial_facts, facts и trace.

Корректировка:
- конечный contract-validation node budget увеличен до 4096; max depth 16, input/output budgets и byte limits трасс не расширяются;
- Horn fixture теперь использует один ground fact и 129 mismatch rules, сохраняя 129 настоящих matcher attempts при меньшем output;
- добавлен regression test, который подтверждает отказ при превышении 4096-node cap.

Следующий обязательный шаг — полный CI Python 3.11–3.14. P0 остаётся открытым: aggregate-byte corruption, mid-flight restart/recovery и end-to-end failure/operation-budget paths.


### Validation node budget refinement (2027-01-02)

CI #53278161490 подтвердил, что 4096 узлов недостаточно для проверки полной bounded Graph/Horn trace: превышение произошло внутри trace на записи 125 (Graph) и 94 (Horn). Предел увеличен до 8192 узлов; depth 16, Agent Factory byte budgets и собственные trace limits сохранены. Regression test проверяет отказ на 8193 узлах при payload ниже byte cap. Новый полный CI обязателен.


### Horn verifier input budget correction (2027-01-02)

CI #53278454908: Graph bounded trace integration passed; Horn executor completed, but verifier input exceeded 65 536 bytes because request inputs and the claimed output were both passed to the verifier. Fixture теперь содержит 9 минимальных фактов и 1 правило с 16 mismatch premises, что создаёт 144 matcher attempts (128 detailed + 16 omitted) при компактных входе/выходе. Оценка canonical JSON: ~46.4 KiB executor output / ~47.4 KiB verifier inputs. Никакие runtime budgets не увеличиваются. Требуется полный повторный CI.


### Horn trace traversal fixture correction (2027-01-02)

CI #53278769778 показал, что fixture с 16 последовательными несовпадающими premises выполняла только 9 attempts: Horn matcher завершает ветвь при первом mismatch. Новая fixture использует 9 фактов и правило p(?x), p(?y), q(?x): две первые premises ветвятся (9 + 81 matches), третья даёт 729 mismatches, всего 819 реальных attempts. Проверяется равенство metrics attempts и trace total, более 128 решений, 128 записанных detail rows и omission branch. Byte budgets остаются прежними.


### Atomic trace preflight / aggregate-byte corruption (2027-01-02)

Полный trace теперь валидируется до создания/перехода child branches: row shape, canonical record size <=4 KiB, aggregate <=64 KiB и sequence prefix. Это предотвращает частичные durable mutations, если суммарный размер превышен после нескольких валидных записей. Добавлен negative integration case с 20 individually-valid records, aggregate >64 KiB, и assertions на неизменность evidence IDs/branch statuses. Следом: mid-flight process restart, independent verifier disagreement, workflow failure и operation/match/expansion budget exhaustion.


### Reconciliation stale branch status repair (2027-01-02)

CI #53279448429 выявил running → running при reconciliation Graph/Horn detail branches и cancellation recovery. Причина — локальный snapshot статуса устаревал относительно durable event history. Перед переходом coordinator перечитывает branch record; переводит только open → running, оставляет уже running/inconclusive без повторного перехода, а иные состояния блокирует fail-closed. Применено также к trace-limit branch. Полный CI обязателен.


### Terminal branch replay compatibility repair (2027-01-02)

CI #53279695018 показал, что stale-snapshot fix слишком рано отклонял уже supported branches на повторной reconciliation. Поправка: перечитывать persisted state и переходить только open → running; не отклонять terminal states до вычисления expected verifier target. После evidence append прежняя fail-closed проверка продолжает разрешать только совпадающий terminal status и блокировать drift. Повторить полный CI.


### Trace sequence scope repair (2027-01-02)

CI #53279805429 выявил, что все validated trace rows повторно использовали final sequence от preflight loop, поэтому ветви разных решений коллидировали по одному branch ID. Теперь sequence заново задаётся как текущий 1-based index в processing loop; тест требует 128 уникальных detail branch IDs. Это и есть первопричина предыдущих running/status conflicts; terminal mismatch checks остаются fail-closed.


### CI repair — keep hash-corruption fixture structurally valid (2027-01-02)

CI #53279950869 завершился failure только в ожидании теста artifact hash corruption: тест одновременно менял trace content и sequence=999, поэтому новый atomic preflight корректно отклонял non-contiguous sequence раньше проверки SHA-256. Исправлен только тест: sequence сохраняется валидным, изменяется поле reason без пересчёта executor output hash. Так проверка изолирует hash integrity и ожидает именно mismatch. Production-код не менялся. Требуется повторный полный CI; P0 остаётся открытым.


### Process interruption / multi-stage SQLite recovery increment (2027-01-02)

CI #53282019316 подтвердил commit 33e85347: Python 3.11–3.14 — success; Python 3.14 — 493/493 tests; Unit tests, bootstrap, diagnostics, runtime platform detection и TUI smoke прошли на всех четырёх jobs.

Следующий regression increment добавляет настоящий process-crash fault injection для Graph и Horn:
- прерывание через SystemExit сразу после durable executor completion, до verifier start;
- новый SQLiteStore/AgentFactory/AgentPlanner после restart и продолжение того же approved workflow;
- второе прерывание после commit первой branch evidence записи, при уже durable verifier verdict;
- повторный restart/replay, завершение всех detail branches, отсутствие повторных executor/verifier completion и duplicate evidence IDs;
- повторная reconciliation и terminal replay должны сохранять неизменные branch statuses и integrity/foreign-key checks.

Этот новый test ещё не запускался в CI. Следующий шаг — проверить его полным matrix; P0 остаётся открытым до CI и оставшихся verifier-disagreement/budget/failure acceptance cases.


### Сквозная проверка verifier rejection и workflow output budget (2027-01-02)

После CI #53282701762 commit ec18eea45175566e92b4856daf71eea78c42f1206222975e99a20c76ca14f68d подтверждён на Python 3.11–3.14; Python 3.14: 494/494 tests, все bootstrap/diagnostics/platform/TUI smoke checks пройдены.

Следующий тестовый инкремент закрывает два coordinator-level failure path:
- Graph executor выдаёт structurally-valid артефакт с намеренно изменённой total_cost; собственный output hash и provenance согласованы, но отдельный Graph verifier должен записать verdict failed, workflow обязан завершиться FAILED, все algorithmic child branches — inconclusive, ни одна — supported.
- AgentRuntime достигает output byte budget на реальном trace-rich Graph result; workflow обязан перейти FAILED до запуска verifier и без verification-completed/branch-supported событий.

Input/operation budgets дополнительно остаются покрыты direct AgentFactory contract tests; этот инкремент проверяет выходной лимит именно через AgentCoordinator/AgentRuntime. Изменения ожидают CI.

### Mid-execution STOP durability (2027-01-02)

Добавлен regression test, который запрашивает STOP непосредственно после успешной reasoning operation, уже committed в SQLite, но до завершения AgentRuntime/verifier handoff. Проверяется CANCELLED terminal state, отсутствие verifier/completion, сохранность operation record после SQLite close/reopen и отсутствие повторного запуска при terminal replay. CI для этого теста ещё не запускался.

Следующий инкремент: end-to-end operation budget enforcement через AgentRuntime/AgentCoordinator (не только AgentFactory contract validation), затем failure/cancellation recovery на оставшихся handoff boundaries. Сверять durable event/operation IDs и immutable committed outputs после restart. Не закрывать P0 до полного CI и всех acceptance criteria.


Последний CI #53284833446 выявил слишком узкий event_type фильтр в новом тесте STOP: operation completion events именуются по capability. Исправление переключает триггер на durable payload operation_status=succeeded. Повторный CI обязателен; до его успеха mid-execution STOP сценарий не считается подтверждённым.

## Текущий follow-up — P0 operation budgets (2027-01-02)

В последнем инкременте добавлены независимая runtime-проверка max_operations, per-step preflight по immutable agent pins и aggregate limit 64 операции на весь workflow DAG. Тесты подтверждают fail-closed до reasoning dispatch и до durable workflow start. Commit и CI status обновляются в WORK_LOG/PROJECT_STATE. После полного зелёного CI продолжить failure/cancellation recovery и remaining P0 acceptance criteria; P0 не закрывать.


## Текущий P0 follow-up — terminal FAILED replay after output-budget rejection (2027-01-02)

Расширен Graph integration test на file-backed SQLite и новый Store/Factory/Planner после отказа max_output_bytes. Критерии: один durable agent.execution_started и agent.output_contract_failed; reasoning OperationRecords сохранены со статусом succeeded; replay возвращает тот же terminal FAILED как duplicate; workflow/execution event IDs и operation IDs/status/result_hash не меняются; integrity/foreign-key checks чистые. Новый тест ожидает полный CI Python 3.11–3.14. Следом продолжить verifier-disagreement failure replay и остальные failure/cancellation/budget acceptance criteria; P0 не закрывать.


### Test repair — output-budget FAILED replay

Исправлено расположение SQLite restart/replay assertions: все assertions относятся к output-budget failure test, verifier-disagreement test не затронут. Требуется полный CI Python 3.11–3.14; production code не менялся.


## Текущий P0 follow-up — verifier-disagreement FAILED replay (2027-01-02)

Расширен Graph verifier-disagreement test: после independent verdict failed и inconclusive child branches выполняется SQLite close/reopen с новыми Store/Factory/Planner. Replay обязан вернуть тот же terminal FAILED как duplicate; execution/task IDs, OperationRecord IDs/status/result_hash, workflow/execution event IDs, branch-evidence IDs и inconclusive statuses неизменны; agent.workflow_verification_failed остаётся ровно один; integrity/foreign-key checks чистые. Полный CI 3.11–3.14 обязателен. P0 не закрывать.


### Исправление ожидания статуса verifier step

После CI #53286741131 тест восстановление negative verifier verdict скорректирован: workflow step в роли verifier обязан иметь status failed при verdict failed, хотя собственный AgentRuntime invocation завершил вычисление. Снимки операций, executions, evidence и replay остаются без изменений. Новый полный CI обязателен.


### Исправление snapshot статуса ветвей

CI #53286886153 подтвердил единственную ошибку в тесте: HypothesisBranch.status — строка, не Enum. Два выражения snapshot исправлены с .status.value на .status; OperationRecord.status по-прежнему Enum и сравнивается через .value. Следующий шаг — полный CI Python 3.11–3.14; P0 остаётся открытым.

### AgentRuntime execution failure and terminal replay (2027-01-02)

Добавлен интеграционный approved workflow с реальной ошибкой вычисления `1/0` внутри ReasoningEngine:
- проверяются durable `reasoning.operation_failed` и ровно один `agent.execution_failed`;
- Coordinator обязан завершить workflow как FAILED; verifier не запускается;
- после закрытия file-backed SQLite используются новые Store/Factory/Planner; replay возвращает тот же terminal FAILED как duplicate;
- operation IDs/status/result_hash, execution/workflow event IDs и terminal event counts не меняются; integrity и foreign-key checks чистые.

Изменение тестовое и документационное; production code и budgets не меняются. Требуется полный CI Python 3.11–3.14. P0 остаётся открытым.

### CI repair — execution-time failure injection (2027-01-02)

CI #53292717873 выявил, что `1/0` отклоняется на этапе Planner preflight и не достигает ReasoningEngine. Тест исправлен: валидное выражение `2+2` проходит proposal/approval, а детерминированный `ZeroDivisionError` инжектируется непосредственно в dispatch `_run_capability` только вокруг `execute_approved`. Это проверяет failure-handling путь ReasoningEngine: durable failed operation, `reasoning.operation_failed`, `agent.execution_failed`, terminal workflow FAILED и SQLite replay. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

### CI repair — restore agent fixtures after SQLite replacement (2027-01-02)

CI #53293107089 выявил, что execution-failure test закрывал `:memory:` Store, создавал новую file-backed SQLite и новый AgentFactory, но не переносил/не активировал в новой БД executor и verifier. Поэтому Planner корректно возвращал BLOCKED. Тест теперь повторно создаёт и активирует оба fixture-агента после открытия новой БД, сохраняя исходный сценарий approved execution-time fault injection и durable FAILED replay. Production code и budgets не меняются; требуется полный CI Python 3.11–3.14. P0 остаётся открытым.


### P0 STOP terminal-failure boundary coverage (2027-01-02)

Расширен StopController regression test: поздний STOP должен отклоняться не только после `agent.workflow_completed`, но и после durable `agent.workflow_failed`. Это дополняет проверку идемпотентного STOP и защищает terminal ordering от переопределения уже зафиксированного failure. Это проверка отказа после terminal commit, не полноценный конкурентный stress test; production code не менялся. Полный CI Python 3.11–3.14 обязателен; P0 остаётся открытым.

### P0 STOP vs terminal workflow failure race (2027-01-02)

Добавлен coordinator-level deterministic race regression: callback получает уже durable `agent.workflow_step_failed`, запрашивает внешний STOP до входа в `_finish_failed` и его terminal transaction. Ожидается, что STOP выигрывает: workflow получает ровно один `agent.workflow_cancelled`, а `agent.workflow_failed` не публикуется. Это проверяет ordering на реальной границе coordinator/event bus; это не многопоточный stress test и не заменяет отдельную SQLite concurrency проверку. Production code не менялся. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

CI follow-up (2027-01-02): первый прогон нового теста выявил ошибку самого тестового модуля — отсутствовал импорт `StopController` (`NameError`), одинаково на Python 3.11–3.14. Добавлен явный импорт из `origin.core.cancellation`; логика теста и production code не менялись. Требуется повторный полный CI.


### P0 — concurrent durable STOP requests across SQLite connections (2027-01-02)

Добавлен настоящий threaded regression test: два независимых SQLiteStore connection одновременно запрашивают STOP для одного workflow. Проверяется сериализация `BEGIN IMMEDIATE`, ровно один durable STOP event/provenance, единый event ID, корректный duplicate result у второго запроса, а также integrity/foreign-key checks. Это закрывает конкурентную идемпотентность STOP между независимыми соединениями; это не подменяет отдельный race test STOP против terminal workflow commit. Production code не менялся. Требуется полный CI Python 3.11–3.14.


### P0 — STOP versus terminal success across independent SQLite connections (2027-01-02)

Добавлен конкурентный coordinator regression: terminal success transaction удерживает SQLite write lock, пока второй поток через отдельный SQLiteStore connection запрашивает STOP. После освобождения terminal transaction фиксирует `agent.workflow_completed`; ожидается, что STOP дождётся сериализации и будет отклонён как поздний с `terminal_event_type=agent.workflow_completed`. Проверяются единственный terminal event, отсутствие durable STOP event, SQLite integrity и foreign keys. В сочетании с тестом STOP-before-terminal и concurrent duplicate STOP это проверяет обе стороны commit ordering на независимых connections. Production code не менялся; требуется полный CI Python 3.11–3.14.


### CI repair — shared approved-workflow fixture for cross-connection STOP race (2027-01-02)

CI #53296027205 завершился failure на Python 3.11–3.14 из-за ошибки тестовой организации: новый cross-connection test вызывал `self._prepared()` из `StopControllerTests`, хотя fixture method находился в другом TestCase. Подготовка approved workflow вынесена в общий module-level helper и используется обоими test classes. Сценарий гонки, assertions и production code не менялись. Требуется повторный полный CI Python 3.11–3.14; P0 остаётся открытым.


### P0 — terminal failure versus concurrent STOP across SQLite connections (2027-01-02)

Добавлен threaded coordinator regression с file-backed SQLite и двумя независимыми SQLiteStore connections. Terminal `agent.workflow_failed` transaction удерживает write lock, пока отдельный поток запрашивает STOP. Ожидается, что terminal failure фиксируется первым, а поздний STOP отклоняется с `terminal_event_type=agent.workflow_failed`; проверяются единственный terminal event, отсутствие STOP event, SQLite integrity и foreign keys. Это симметрично проверке terminal success против позднего STOP и дополняет сценарий STOP, выигрывающего до terminal failure. Production code не менялся; требуется полный CI Python 3.11–3.14.

### STOP during partial Graph/Horn evidence reconciliation (2027-01-02)

Следующий regression проверяет durable STOP после независимого verifier verdict и после commit первой branch-evidence записи, но до завершения reconciliation. Процесс прерывается сразу после фиксации STOP; после SQLite close/reopen новые Store/Factory/Planner должны восстановить тот же workflow как CANCELLED, завершить только уже подтверждённую evidence reconciliation без дубликатов, не запускать повторно executor/verifier и не публиковать workflow_completed. Проверяются все Graph/Horn evidence IDs, branch lifecycle, integrity и foreign keys. Требуется полный CI Python 3.11–3.14.

### CI repair — STOP during partial Graph/Horn reconciliation (2027-01-02)

CI #53298487235 выявил неверную точку fault injection: coordinator сначала сохраняет algorithmic evidence с verdict=pending сразу после executor completion, ещё до запуска verifier. Поэтому первый вызов record_branch_evidence не мог сопровождаться durable verifier event. Тест исправлен: он пропускает pending phase и имитирует STOP только после появления durable independent verifier event, на первом последующем reconciliation evidence row. Это сохраняет реальную границу «verdict уже durable, reconciliation ещё не завершена». Production code не менялся; требуется повторный полный CI Python 3.11–3.14.

### CI repair — distinguish durable algorithmic evidence from partial verdict reconciliation (2027-01-02)

CI #53299061459 подтвердил, что fault injection теперь попадает после durable verifier verdict, но тест ошибочно ожидал одну evidence-запись. Все Graph/Horn evidence rows закономерно сохраняются заранее при executor completion с verdict=pending; независимая проверка затем меняет lifecycle ветвей. Тест теперь проверяет полный неизменный набор evidence/trace rows и ровно одну уже переведённую в supported/pruned ветвь при остальных running. Это фиксирует частичную reconciliation по состояниям ветвей, а не по количеству уже durable algorithmic evidence. Production code не менялся; требуется повторный полный CI Python 3.11–3.14.

### CI repair — assert the durable Graph/Horn budget failure cause (2027-01-02)

CI #53300682723 завершился failure на Python 3.11–3.14: production execution корректно завершал workflow как FAILED, но тест ошибочно искал подробную причину в агрегированном `result.error`, где `ReasoningExecutionError` намеренно возвращает обобщённое сообщение. Исправлена проверка: конкретная причина лимита теперь подтверждается по durable `reasoning.operation_failed` event в task event log (`payload.error`). Проверка fail-closed workflow, отсутствия verifier и отсутствия успешного terminal event сохранена. Production code и лимиты не менялись; требуется повторный полный CI Python 3.11–3.14. P0 остаётся открытым.
### CI repair — assert the coordinator's durable executor failure event (2027-01-02)

CI #53301230022 завершился failure на Python 3.11–3.14: тест искал `agent.execution_failed`, но AgentCoordinator при неуспешном AgentRuntime публикует workflow-level событие `agent.workflow_step_failed` с `agent_id`, `role` и `step_id`. Исправлена проверка на фактический durable coordinator event для executor. Проверки точной Graph/Horn причины по task event, terminal FAILED, отсутствия verifier dispatch/verdict и отсутствия workflow_completed сохранены. Production code не менялся; требуется полный CI Python 3.11–3.14. P0 остаётся открытым.
### P0 — Horn verifier disagreement and terminal replay (2027-01-02)

Добавлен симметричный Graph disagreement integration test для Horn: executor выдаёт структурно корректный Horn artifact с подменённой `metrics.final_fact_count`; AgentRuntime сохраняет согласованный output hash, но независимый Horn verifier обязан отклонить ложную метрику. Проверяется durable workflow FAILED, единственный verifier-failed verdict, отсутствие workflow_completed, все Horn child branches inconclusive, уникальность evidence IDs и неизменность operation/execution/workflow/evidence/branch snapshots после SQLite close/reopen и terminal replay. Проверяются integrity и foreign keys. Изменение тестовое; production code не менялся. Требуется полный CI Python 3.11–3.14. P0 остаётся открытым.
### P0 — symmetric Graph/Horn trace corruption matrix (2027-01-02)

Расширен negative integration test до полного cross-product: Graph и Horn каждый проверяются на (1) изменение trace при старом executor output SHA-256 и (2) структурно некорректную запись при согласованном новом output SHA-256 и соответствующем verifier checked hash. Graph shape corruption меняет decision на неизвестное значение; Horn — matched на строку вместо bool. Для всех четырёх случаев проверяется fail-closed до новых изменений: branch status snapshots и набор durable evidence IDs должны остаться неизменными. Production code не менялся. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

### Следующий P0 increment — Graph/Horn budget failure replay (2027-01-02)

Проверка исчерпания `max_expansions` и `max_rule_matches` дополнена file-backed SQLite restart/replay. После durable FAILED новый Store/Factory/Planner должен вернуть тот же terminal event как duplicate без повторного запуска executor/verifier; IDs событий, операций, статусы и result hashes должны остаться неизменными. После зелёного CI продолжить оставшиеся failure/cancellation recovery и сверку P0 acceptance criteria. Не закрывать P0 до полного покрытия.


### P0 increment — Horn trace byte-budget symmetry (2027-01-02)

Проверить отдельно для Horn превышение лимита одной записи (4 KiB) и агрегатного trace (64 KiB), с пересчитанными executor/verifier hashes. Отказ должен происходить на byte-budget validation до изменения evidence IDs и branch statuses. Это закрывает асимметрию существующих Graph/Horn byte-budget negative tests; далее сверить оставшиеся P0 acceptance criteria и проверить CI.

### Следующий P0 increment — verifier event/provenance binding (2027-01-02)

Проверить, что durable verifier event непосредственно ссылается на единственную provenance-запись результата проверки, а сама запись сохраняет lineage обеих сторон handoff: executor step и отдельного verifier execution. Replay обязан отклонять отсутствующую/чужую event-ссылку, неполную causal lineage, несовпадающие verifier output hash или details до любых изменений hypothesis/branch/evidence. Не ослаблять fail-closed и SQLite restart/replay проверки.
