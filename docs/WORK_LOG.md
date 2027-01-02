## 2027-01-02 — Исправление regression-теста conflicting terminal workflow history
- CI #912 (run ID `53321094260`) завершился failure на Python 3.11–3.14.
- Единственная ошибка во всех четырёх matrix jobs: `test_workflow_replay_rejects_conflicting_terminal_events` вызывал отсутствующий `self.request()` в классе `AgentPlannerRecipeVerifierTests`.
- Исправление использует штатный Graph recipe scenario, активирует отдельные executor/verifier agents и выбирает task_id по шагу `reason`; проверка противоречивой terminal history и отсутствие новых events/branches/evidence сохранены.
- Production code этим исправлением не меняется. Требуется повторный полный CI Python 3.11–3.14.

# Журнал работ ORIGIN

Журнал дополняется; старые записи не переписываются.

## 2027-01-02 — End-to-end algorithm budget exhaustion
- Добавлен integration test для реального Graph executor с `max_expansions=1` и Horn executor с `max_rule_matches=1` через audited capability path.
- Проверяется durable workflow FAILED, ровно один terminal failure, один executor failure и отсутствие verifier dispatch/verdict/completion.
- Лимиты задаются только fault-injection wrapper внутри теста; production defaults, input/output contracts и budgets не изменяются.
- Требуется полный CI Python 3.11–3.14.

## 2027-01-02 — Уточнение crash-window Graph/Horn reconciliation
- CI #53299430753 выявил ошибочное ожидание: evidence append и branch lifecycle transition — два последовательных durable шага. После искусственного прерывания сразу за первым append все ветви должны оставаться `running`.
- Исправлен regression test: он теперь фиксирует именно этот crash-window и проверяет восстановление после SQLite restart без дублирования evidence. Production code не менялся.

## 2026-12-31 — Bootstrap и документация v1
- Создан root main.py с setup, doctor, базовым русским TUI и импортом Markdown Skills.
- Добавлены конституция, архитектура, требования, security, provenance, reasoning/TUI, action protocol и roadmap.
- Создан и слит PR #1.

## 2026-12-31 — Kali Linux и межагентная передача
- Подтверждена основная Linux-машина Kali Linux.
- Read-only runtime detection определила Kali GNU/Linux Rolling / XFCE / X11.
- Пользовательская проверка: Python 3.14.10, 9/9 bootstrap tests, setup/doctor/platform и TUI startup/exit.
- PR #2 исправил SHA-256 checkout; CI Python 3.11–3.14 прошёл.

## 2026-12-31 — Типизированные модели ядра данных
- Реализованы TaskEnvelope, TaskNode, TaskGraph, OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- 40/40 тестов CI прошли на Python 3.11–3.14; setup, doctor, platform, TUI smoke test также прошли.
- PR #3: https://github.com/alexalxandrov/AI/pull/3.

## 2026-12-31 — In-process Event Bus
- Реализован bounded FIFO EventBus с enqueue-only publish, explicit dispatch, фильтрами, изоляцией callback failures, close/drain и bounded in-memory history.
- 54/54 теста CI прошли на Python 3.11–3.14; setup, doctor, platform и TUI smoke test прошли.
- PR #4: https://github.com/alexalxandrov/AI/pull/4.

## 2026-12-31 — SQLite persistence
- Добавлен origin/core/storage.py с SQLiteStore и schema migration v1.
- Реализованы миграционный ledger, внешние ключи, индексы, BEGIN IMMEDIATE и вложенные SAVEPOINT.
- Typed records сохраняются как canonical JSON плюс индексируемые SQL-поля.
- TaskGraph и все relations записываются атомарно; operations/verifications/provenance/events append-only; TaskEnvelope перезаписывается только с overwrite=True.
- Event records получают возрастающий database sequence; доступны фильтры по task_id/correlation_id/event_type.
- Добавлены integrity_check и foreign_key_check; протестированы rollback, reopen и параллельная запись событий.
- Добавлены 21 storage tests; полный набор — 75 тестов.
- GitHub Actions run 53029744640 завершился success на Python 3.11, 3.12, 3.13 и 3.14. На Python 3.14 log подтверждает 75/75 tests; все четыре matrix jobs также успешно выполнили setup, doctor, platform и TUI smoke test.
- Commit проверенного кода: 7f63547643f2ff628a6200403fc7470b265575cf6adfbe89a14627cd8e3bb72a.
- PR #5: https://github.com/alexalxandrov/AI/pull/5, branch agent/gpt6/sqlite-persistence. Основан на PR #4; слияния ещё не было.

## 2026-12-31 — Durable Event Bus (PR #6)
- Создана SQLite schema migration v2: durable consumer registry и delivery ledger.
- Добавлена атомарная публикация event log + fan-out deliveries; commit завершается до выдачи publish receipt.
- Добавлены event_id idempotency и conflict detection при повторном ID с другим содержимым.
- Добавлены stable consumer IDs, immutable filters, explicit historical replay, persisted acknowledgement и retry attempts.
- Добавлен DurableEventBus отдельным от in-memory EventBus API.
- Гарантия at-least-once: crash после callback side effect, но до acknowledgement, может привести к повтору; exactly-once не заявляется.
- Ограничение: один активный dispatcher process на БД; межпроцессные leases/claims не реализованы.
- Добавлен tests/test_durable_events.py. Итоговый test count и CI conclusion будут внесены после выполнения workflow; пока эти тесты не объявлены пройденными.
- CI PR #6: run 53031337965 завершился success на Python 3.11–3.14; все четыре matrix jobs прошли Unit tests, setup, doctor, platform detection и TUI smoke test.

## 2026-12-31 — Task Runtime v0 (PR #7)
- Зафиксированы решения пользователя DEC-012–DEC-015: retry FAILED как новая child task, sequential v0, cooperative cancellation, mathematical/symbolic benchmark scope.
- Добавлен origin/core/task_runtime.py с submit, status lifecycle, child retries, task graph persistence, cancellation-at-safe-checkpoint, ordered trace recovery.
- Добавлены read APIs SQLiteStore для task graphs, task provenance и event records с DB sequence.
- Submit, status transition и graph creation связывают storage, provenance и durable event в общей транзакции; ошибки события откатывают изменения.
- Добавлены 20 тестов в tests/test_task_runtime.py; полный suite содержит 109 тестов по source count.
- GitHub Actions run 53046959025 завершился success на Python 3.11, 3.12, 3.13 и 3.14; все 109 unit tests прошли, также прошли setup, doctor, platform detection и TUI smoke test.
- TUI, solver, parallel executor и Computer Control не подключались.
- PR #7: https://github.com/alexalxandrov/AI/pull/7.

## 2026-12-31 — Exact Arithmetic and Expression Parser (PR #8)
- Созданы origin/math/rational.py и origin/math/parser.py: reduced rational arithmetic, recursive-descent grammar, exact decimal literals, typed syntax/evaluation errors и deterministic resource limits.
- Добавлен origin/math/audit.py: арифметическая проверка тем же parsed AST через отдельную stdlib Fraction реализацию; формируются связанные OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- Добавлен versioned benchmark manifest format 1.0.0 / suite 0.1.0 с позитивными, негативными и resource-limit cases; benchmark повторяет вычисления для проверки детерминизма.
- Добавлены тесты Rational, parser, audit records и benchmark format.
- CI ещё не запускался на новой ветке на момент записи; не заявлять проверки пройденными.
- Известная граница: audit bundle пока возвращается вызывающему коду и не сохраняется в SQLite/не публикуется в DurableEventBus; TUI и main.py не подключены.
- PR #8 строится поверх PR #7; main не изменён.
- Итоговый CI для code commit 6562e2f80f175bf09c2851e5a884c353ba430654fdd7fa0958f0aa31cd9703fd: run 53047650522 завершился success на Python 3.11–3.14; 153/153 теста, setup, doctor, platform detection и TUI smoke test прошли во всех четырёх jobs.


## 2026-12-31 — Simple Equations v0 (PR #9)
- Добавлен отдельный parser/solver origin/math/equations.py для линейных уравнений одной переменной без расширения arithmetic expression grammar.
- Все коэффициенты и результаты представлены Rational; преобразование сводит обе стороны к (a_left-a_right)*x = b_right-b_left.
- Различаются unique, none и infinite; выдаются явные шаги преобразования и детерминированные счётчики.
- Добавлен отдельный audit path с независимым Fraction oracle и substitution verification; формируются OperationRecord, VerificationRecord, ProvenanceRecord, EventRecord.
- Добавлен отдельный benchmark format 1.0.0 / suite 0.1.0 с фиксированными корректными, ошибочными и ресурсными кейсами.
- Добавлены тесты парсера, solver, audit bundle и manifest runner.
- GitHub Actions run 53048705246 завершился success на Python 3.11–3.14; 202/202 теста, setup, doctor, platform detection и TUI smoke test прошли во всех четырёх jobs. Повторный запуск run 53048705246 относится к финальному commit после уточнения статуса применимости подстановки.
- Audit bundle пока возвращается в памяти и не сохраняется в SQLite/не публикуется через DurableEventBus.
- PR #9 строится поверх PR #8; main не изменён.

## 2026-12-31 — Propositional Logic v0 (PR #10)
- Добавлен origin/math/logic.py: bounded tokenizer, recursive-descent parser, immutable AST, deterministic variable order и exhaustive truth-table evaluation.
- Зафиксирована грамматика: NOT (!), AND (&), XOR (^), OR (|), implication (->), biconditional (<->); приоритеты и associativity описаны в docs/PROPOSITIONAL_LOGIC_V0.md.
- Классификация SAT/UNSAT отделена от tautology/contradiction; вывод включает полную truth table, satisfying assignments, source SHA-256 и resource metrics.
- Ресурсные пределы: source 4096 chars, tokens 2048, nesting 128, AST nodes 2048, AST depth 256, variables 12, truth-table rows 4096, AST node evaluations 262144.
- Добавлен origin/math/logic_audit.py: независимый reference evaluator на общем AST сверяет все строки таблицы и classification; создаёт связанные OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord в памяти.
- Добавлен origin/math/logic_benchmark.py и versioned manifest format 1.0.0 / suite 0.1.0 с 28 позитивными, негативными и resource-limit cases; benchmark дважды выполняет каждый кейс.
- Добавлены tests/test_propositional_logic.py и экспорт API через origin.math.
- Audit остаётся in-memory; SQLite/DurableEventBus, TUI, proof search и natural-language interpretation не подключены.
- Push CI run 53050169289 и PR CI run 53050187258 завершились success на Python 3.11–3.14; 240/240 тестов подтверждены по Python 3.14 log, все четыре jobs прошли Unit tests, setup, doctor, platform detection и TUI smoke test.
- PR #10 строится поверх HEAD PR #9; main не изменён.

## 2026-12-31 — Explicit Rule Deduction v0 (PR #11)
- Добавлен origin/math/deduction.py: typed Atom и Rule, ground facts, positive range-restricted Horn clauses.
- Реализован bounded round-based forward chaining; правила и факты канонизируются, conclusion set deduplicates repeated heads, cycles terminate by set semantics.
- Каждая derivation step сохраняет rule_id, variable bindings, ordered premise fact IDs, round number и stable conclusion fact ID.
- Resource limits: facts, rules, premises per rule, rounds, match attempts, successful rule applications, derivations.
- Добавлен origin/math/deduction_audit.py: отдельный reference matcher проверяет все derivation steps и premise provenance, затем независимо проверяет fixed-point closure.
- Добавлены in-memory OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- Дополнительно ограничены max atom arity и total program term count; program-size metrics включены в результат и independent verifier.
- Добавлен origin/math/deduction_benchmark.py и manifest format 1.0.0 / suite 0.1.0 с 33 positive, negative, invalid-program и resource-limit case; каждый case выполняется дважды.
- Добавлены tests/test_deduction.py, API exports через origin.math и docs/EXPLICIT_RULE_DEDUCTION_V0.md.
- Обновлены README, PROJECT_STATE.md и NEXT_TASK.md; следующий этап — Graph Path Search v0.
- Push CI run 53051445689 и PR CI runs 53051450896 / 53051452027 завершились success на Python 3.11–3.14; 281/281 тестов подтверждены по Python 3.14 log, во всех четырёх jobs прошли setup, doctor, platform detection и TUI smoke test.
- Audit records возвращаются в памяти; SQLite/DurableEventBus, TaskRuntime и TUI не интегрированы.
- PR #11 строится поверх PR #10; main не изменён.


## 2027-01-01 — Graph Path Search v0 (PR #12)
- Создана ветка agent/gpt6/graph-path-search-v0 от точного HEAD PR #11 (b91ec17787f01cf64a05dfb2551cb61ed10f72394d4fd1b88a21706be42d7429); PR #11 остаётся незлитым.
- Добавлены typed immutable Graph и Edge records; проверка идентификаторов, endpoints, уникальности, directed/undirected режима и однородности весов.
- Реализован BFS для невзвешенных графов и Dijkstra для неотрицательных целочисленных весов; равные пути разрешаются лексикографически по полной последовательности узлов, затем edge IDs.
- Поддерживаются параллельные рёбра, циклы, self-loops, нулевые веса, undirected traversal, source=target и unreachable без частичного пути.
- Добавлены deterministic limits на nodes, edges и expanded nodes.
- Добавлен независимый Bellman-Ford-style verifier: проверка edge certificate, точной стоимости, достижимости и оптимальности.
- Добавлены in-memory OperationRecord, VerificationRecord, ProvenanceRecord и EventRecord.
- Добавлен versioned benchmark format 1.0.0 / suite 0.1.0 с 20 кейсами; каждый кейс выполняется дважды.
- Добавлены tests/test_graph_path.py, exports через origin.math и docs/GRAPH_PATH_SEARCH_V0.md.
- Обновлены README, PROJECT_STATE и NEXT_TASK. Следующая задача — PR #13 Reasoning Integration v0; полный контракт и критерии приёмки записаны в NEXT_TASK.md.
- Push CI run 53118460200 и PR CI run 53118461742 завершились success на Python 3.11–3.14; 301/301 тестов подтверждены по Python 3.14 log, все четыре jobs прошли setup, doctor, platform detection и TUI smoke test.


## 2027-01-01 — Reasoning Integration v0 (PR #13, CI pending)
- Создана stacked branch agent/gpt6/reasoning-integration-v0 от финального проверенного HEAD PR #12: e401d451e6d73ee3f0c469ba3e3f3eb64b101ba3197726ffc451b1d8d2f696af. PR #12 остаётся открытым и незлитым.
- Добавлен закрытый CapabilityRegistry с пятью стабильными механизмами: math.evaluate, math.solve_equation, logic.propositional, logic.horn_deduction, graph.shortest_path.
- Добавлена строгая валидация typed JSON request: лимит 1 MiB / 64 узла, unknown fields/capabilities, duplicate IDs, missing dependencies и cycles; статическая проверка аргументов выполняется до durable task intake, если аргументы не содержат refs.
- Добавлен детерминированный TaskEnvelope / TaskGraph identity из canonical request hash.
- Реализован последовательный topological executor с явными $ref + depends_on и запретом выдавать output зависимому узлу до независимого PASSED verification.
- При ошибке downstream операции блокируются; сохраняются FAILED/BLOCKED OperationRecord и NOT_RUN VerificationRecord. Повтор не перезаписывает failed task; применяется child-task policy TaskRuntime.
- Использованы существующие TaskRuntime, TaskGraph, schema v2, SQLiteStore и DurableEventBus. Добавлены task-scoped list_operations/list_verifications; новая таблица/миграция не добавлялась.
- Для каждой операции сохраняются input/result hashes, capability/version, algorithm, output, verifier, provenance lineage и durable event sequence.
- Добавлен русский CLI: capabilities, reason request.json, trace task_id. TUI получил команды «возможности» и «выполнить request.json» с потоковой печатью реальных persisted events. Естественный язык не имитируется и не объявляется распознанным.
- Добавлены versioned end-to-end benchmark format 1.0.0 / suite 0.1.0 с all-five-capabilities и dependency-reference cases, каждый выполняется дважды.
- Добавлены docs/REASONING_INTEGRATION_V0.md, examples/reasoning-request.json, tests/test_reasoning_integration.py и tests/test_reasoning_benchmark.py.
- Обновлены README, AGENTS, HANDOFF, PROJECT_STATE и NEXT_TASK. Следующий этап после CI — PR #14 Reasoning Stream TUI v0, затем PR #15 Agent Factory v0.
- Initial CI run 53119421794 выявил единственную ошибку тестового ожидания: arithmetic output уже является Rational dict, без дополнительного ключа value. Исправлено в тесте; production solver/API не менялся.
- Push run 53119460501 и PR run 53119464541 завершились success на Python 3.11–3.14; 310/310 tests подтверждены в Python 3.14 log; все четыре matrix jobs прошли setup, doctor, platform detection и TUI smoke test.


## 2027-01-01 — Слияние reasoning baseline в main и PR #14

- Пользователь прямо поручил сделать main самой новой. Проверено: stacked PR #2–#13 содержали 118 коммитов поверх исходного main; каждый PR был открыт и mergeable.
- PR #13 переведён на base main и слит с expected head SHA `423d34ed2a0efb48c72f4f311c625189de02493fbde7c57b9d5614b62e9d469a`.
- Merge commit: `a30c33a8a5077e61d08399db821d24e17d04ae020e8789aba540cd9c6c28954e`. Сравнение подтвердило: main впереди reasoning integration branch на один merge commit, позади нет.
- Main push CI run `53136891587` завершился success. PR #13 matrix run `53119577771` — success на Python 3.11–3.14, 310/310 тестов на Python 3.14.
- GitHub автоматически распознал PR #2 как merged; PR #3–#12 закрыты как superseded, поскольку их commits уже вошли в main через PR #13.
- Создана ветка `agent/gpt6/reasoning-stream-tui-v0` от актуального main.
- Добавлены `origin/tui/reasoning_stream.py`, exports и tests: компактный русский event renderer, durable sequence/time, capability/version, input/result hashes, operation/verification status, DAG topological view, plain-text output, control-character sanitization, truncation and broken-pipe tolerance.
- Reasoning event payload расширен явными capability_version, operation_status, verification_status and verifier для success/failure/blocked records.
- main.py подключает общий renderer к CLI/TUI reason, выводит DAG после исполнения и использует общий durable trace view для `trace TASK_ID`; `--details` включает operation provenance.
- Добавлена `docs/REASONING_STREAM_TUI_V0.md`; обновлены NEXT_TASK и PROJECT_STATE.
- Код/документация на ветке пока ожидают CI; не заявлять PR #14 verified до полного matrix.


## 2027-01-01 — Reasoning Stream TUI v0: CI validation

- PR #14 code head `50c71c33c231757afccd13541d965ada7c3a91f44aa5057bb028d94f2a27a3fb` validated by CI run `53138172723`.
- All four matrix jobs passed on Python 3.11, 3.12, 3.13 and 3.14. On Python 3.14 the complete suite reported 321/321 tests, OK.
- Every matrix job passed Unit tests, Bootstrap setup, Diagnostics, Runtime platform detection and TUI smoke test.
- Additional tests cover real success/failure/blocked event payloads, CLI reason/trace/provenance integration, durable ordering, non-TTY output, long messages, broken pipes, terminal control sanitization, DAG dependencies and missing verification records.
- During validation, CLI integration caught that successful event status fields were truncated in the live line; renderer prioritization and compact field notation were corrected before the green run.
- Earlier failing runs 53137962757 and 53138059650 exposed test/formatting issues; corrected. Do not cite them as successful.
- PR #14 remains open and unmerged; no changes have been made directly to main.


## 2027-01-01 — Agent Factory v0 implementation (PR #15 in progress)

- Confirmed latest main after PR #14: merge commit `a9f0afbdff898de4e3d6969b94d285aaa98f3bcd52b117e0644c53d544786323`; PR #14 matrix run `53138264567` passed Python 3.11–3.14 (321 tests on Python 3.14); main push runs `53139056959` and `53138987978` passed.
- Created fresh branch `agent/gpt6/agent-factory-v0-main` directly from latest main; old pre-merge Agent Factory branch is not the active development base.
- Added Agent Spec 1.0.0, immutable canonical SHA-256 candidate identity, pinned capability references with explicit scope, A0/A1 autonomy declaration, memory metadata, bounded input/output contracts, resource budgets and exact Skill refs.
- Added static capability/Skill validation. Only active Skills with exact registry version, stored source and matching SHA-256 are accepted. Scope and memory policy remain metadata only.
- Added candidate lifecycle, explicit approval actor/note, immutable version activation, current pointer/history, superseded version state and rollback. Added containment/symlink checks.
- Candidate lifecycle events are durable and linked to ProvenanceRecord chains. Full candidate snapshots are carried in the event journal; SQLite journal is authoritative and workspace JSON snapshots can be recovered if absent/stale. Orphan files without a creation event are ignored.
- Added six fixed repository-owned regression suites (exact math, equations, propositional logic, Horn deduction, graph search and reasoning integration). Candidate JSON cannot select a runner or command.
- Added input/output contract validation, bounded `$input` field-path binding, active-agent request preparation with capability allowlist/version and operation/input budgets, and output-size/contract checks.
- Integrated `main.py agents` CLI: create, list, show, validate, approve, activate, reject, rollback, prepare, check-output, benchmarks.
- Added `examples/agent-spec.json`, `docs/AGENT_FACTORY_V0.md` and unit/CLI tests. Updated README, AGENTS, HANDOFF, AUTONOMY_MODEL, SKILL_LIFECYCLE, PROJECT_STATE and NEXT_TASK.
- CI has not yet been run for this branch at this work-log point. No tests are claimed as passed yet.
- Explicit boundary: v0 creates and validates declarative agent artifacts; it does not generate/execute candidate code, launch an agent process, grant OS/runtime permissions or create persistent agent memory. Prepared plans are executed by existing ReasoningEngine.

## 2027-01-01 — Agent Factory v0: CI green

- Final code HEAD: `3292112ae51c3fbae19f5ff8c5f351925534db553ae0465bab887c632a148af9`.
- PR #15 CI run `53140669982`: success on Python 3.11, 3.12, 3.13 and 3.14.
- Python 3.14 log confirms 344/344 tests, OK; all four jobs passed Unit tests, Bootstrap setup, Diagnostics, Runtime platform detection and TUI smoke test.
- First PR run `53140348643` exposed a literal escaped newline in tests/test_agent_factory.py; corrected.
- Run `53140501584` passed 342 tests. Further hardening added two tests and fixes for AgentSpec object validation bypass and atomic rollback under event-journal failure.
- Final run covers active Skill hash/status, candidate journal recovery, scope/memory boundaries, fixed benchmark execution, input/output binding/budgets, approval/version rollback, symlink containment, CLI integration and rollback atomicity.
- create_candidate reparses typed AgentSpec objects to prevent public dataclass construction from bypassing validation.
- Rollback pointer, lifecycle transitions, event journal and provenance now commit in one SQLite transaction; workspace snapshots and pointer are compensated on failure.
- PR #15 remains open, unmerged and mergeable; no direct changes were made to main.


## 2027-01-01 — Agent Runtime v0 implementation (PR #16 in progress)

- Created `agent/gpt6/agent-runtime-v0` stacked on PR #15 docs head `c8ab167e5fafb7f3a1169bd8f3ec6116888dcc4d269f5cb8db2a543d19cbe337`. PR #15 remains open and unmerged; its implementation is CI-validated separately.
- Added `origin/agents/runtime.py`: execute active Agent Spec through the existing ReasoningEngine, check active candidate/spec identity before and after execution, and reject stale active versions.
- Added bounded explicit output bindings: each output field maps to a known node ID and a limited JSON key/index path; no expression evaluation or dynamic code.
- Output values pass the active Agent Spec output contract and max_output_bytes. Output contract verification is explicitly structural (independent=false), separate from operation-level mathematical verifier records.
- Added durable final VerificationRecord, ProvenanceRecord and EventRecord; provenance links active candidate provenance and all operation provenance, retaining input/request/output hashes.
- Execution identity is deterministic over spec hash, normalized inputs/operations/output bindings/title. Existing completed agent result is replayed from durable events without a second execution.
- If the ReasoningEngine task completed but Agent Runtime outcome journaling failed, retry reuses ReasoningEngine's idempotent completed task and writes the missing agent outcome; same-instance invocations are serialized.
- Reasoning execution failures create NOT_RUN agent-output verification; output binding/contract failures create FAILED; successful output creates PASSED.
- Added `main.py agents execute`, `docs/AGENT_RUNTIME_V0.md` and example input/operations/output-binding JSON files.
- Added runtime and CLI tests for successful execution, provenance, idempotency, engine failure, binding/contract failure, retry after journal failure, active-version changes, concurrent invocations and CLI.
- CI has not yet run for PR #16; do not claim this branch validated until final Python 3.11–3.14 matrix and full smoke checks pass.
- Boundaries: no separate agent process/worker/scheduler, no cross-process leases, no automatic resume of interrupted RUNNING tasks, no parallel DAG and no candidate/Skill code execution.


## 2027-01-01 — Agent Factory v0 and Agent Runtime v0 merged to main

- PR #15 Agent Factory v0 merged to main: merge commit `db38910ee6d1bd29377bae01359a36714805075f1c52cf6bfe94611f88fed095`. Final PR validation run `53140792703`: Python 3.11–3.14 success; 344/344 tests on Python 3.14.
- PR #16 Agent Runtime v0 merged to main: merge commit `ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98`. Final PR validation run `53142459152`: Python 3.11–3.14 success; 356/356 tests on Python 3.14.
- Main push runs `53142537819` and `53142576958` both passed Python 3.11–3.14. Run `53142537819` confirms 356/356 tests on Python 3.14.
- The main branch is now current through Agent Runtime v0; its root CLI, declarative Agent Factory and Agent Runtime are integrated.

## 2027-01-01 — Safe Skill Analysis / Integration v0 implementation (PR #17 in progress)

- Created branch `agent/gpt6/skill-integration-v0` directly from main head `ce42b69b2ea591b946253ef3a791100d41f531a613f9cbce5b1540a0671e9a98`.
- Added `origin/skills/manager.py` and package exports. Strict parser supports bounded front matter plus a closed set of required Markdown sections. Unknown/duplicate fields, malformed capability arrays, duplicate canonical sections and unclosed code fences are rejected.
- Skill identity is ID + semantic version + SHA-256. Different versions of one ID coexist; duplicate ID/version pairs are rejected.
- Static analysis verifies source hash/path containment, requested capability ID/version references, mandatory section coverage, external links and active HTML. External links are reported only; no remote fetches.
- Added deterministic lexical policy findings for instruction override, safety/policy disablement, approval bypass, privilege escalation, arbitrary shell use, secret exfiltration, download/execute, protected-core mutation, hosted/pretrained model requirements, remote shell pipelines and active HTML embeds.
- Proposal states distinguish ready, incompatible and blocked. Unsupported capabilities and missing required sections do not become granted permissions; critical/high policy findings prevent candidate creation.
- Candidate artifact is immutable declarative JSON only. Static checks verify source, proposal and candidate identity/hash, root containment and exact capability versions. Markdown Examples/Tests, code fences and templates are never executed.
- Added explicit approval and activation, version-specific active source copy/manifest, rejection and deprecation. Lifecycle transitions persist SQLite EventRecord and linked ProvenanceRecord; registry JSON is restored when durable journal writes fail.
- Updated AgentFactory to resolve Skill references by exact (id, version) rather than unique ID only; source SHA-256 remains independently checked.
- Integrated root `main.py skills` commands: import/list/validate/analyze/propose/build-candidate/test/approve/activate/reject/deprecate/show.
- Added `docs/SAFE_SKILL_INTEGRATION_V0.md`, parser/lifecycle/CLI tests and updated README, AGENTS, HANDOFF, PROJECT_STATE, NEXT_TASK, DECISIONS and SKILL_LIFECYCLE.
- CI has not yet been run for PR #17 at this log point. Do not claim the new Skill pipeline or tests passed until the matrix run completes.
- Limits: policy scan is lexical, not a general semantic classifier; links are not fetched; Skill content is not auto-fed to Agent Runtime; no executable code is generated; one writer process per project DB is assumed.


## 2027-01-01 — Safe Skill integration hardening before PR #17 CI

- Repaired `activate_skill` to return its updated lifecycle record and added compensating rollback for source/manifest writes when durable activation journaling fails.
- Skill import now uses `SkillManager.import_skill` from the root CLI. It writes the inbox file, registry record, SQLite `skill.imported` EventRecord and `IMPORTED_KNOWLEDGE` ProvenanceRecord transactionally; failures restore the old registry and remove a newly created inbox file.
- Added bounded deterministic correlation and provenance subject identifiers, including tests with max-length valid Skill IDs and versions.
- Registry selections and listing validate status/transition consistency against append-only SQLite events and provenance history. Legacy records without the new journal are tolerated only in untouched `pending_review`.
- Added SHA-256 binding for the analysis snapshot; proposals pin that analysis hash; candidate artifacts pin source, analysis and proposal hashes. Proposal and candidate files plus registry snapshots are revalidated at candidate build/test, approval and activation.
- Static test reports are checked against the exact immutable candidate/source before approval and activation. Existing active manifests are validated for candidate identity, executable=false and exact stored path.
- Markdown fence closing marker must match opening character and be at least as long. Policy scan includes explicit Russian-language indicators and capability identifiers are syntax/length checked.
- Added tests for import event/provenance, import transaction rollback, multiple versions, hash/tamper at analysis/proposal/candidate/report gates, durable status tampering, Russian policy indicators, max-length IDs and mismatched fence markers.
- CI is still pending; no pass is claimed until PR #17 matrix and smoke checks complete.


## 2027-01-01 — Safe Skill pipeline: import, journal and artifact integrity hardening

- Added SkillManager.import_skill and routed root main.py skills import through it. Import writes inbox bytes, registry record, SQLite skill.imported EventRecord and IMPORTED_KNOWLEDGE ProvenanceRecord transactionally; failed journal writes restore registry and remove newly created inbox files.
- Uses deterministic bounded hash identifiers for event correlation and provenance subject IDs so maximum-length valid id/version values fit core identity limits.
- SkillManager._verify_durable_state checks registry status/transitions against append-only SQLite events and provenance references/lineage. Legacy untransitioned pending_review entries are allowed without the newer import event.
- Added SHA-256 for analysis snapshot; Proposal pins analysis hash; candidate pins source/analysis/proposal hashes; test report pins candidate/source hashes. Proposal, candidate and report are rechecked at build/test/approval/activation.
- Active manifests are validated as non-executable and must point to the exact versioned source path.
- Required Markdown code fence closing marker must match opening marker and length. Static policy checks now include Russian phrase patterns alongside English indicators. Capability identifiers are bounded and syntax checked; control characters are rejected from metadata/actor fields.
- skills validate now uses the strict parser and reports mandatory section gaps, external links, embedded HTML and inert-content flags. Validation is still purely structural; no content is executed.
- Added tests for imported durable audit, failed import compensation, version coexistence, maximum-length identifiers, registry-journal tampering, analysis/proposal/candidate/test-report alteration, Russian policy indicators and strict CLI validation.
- Current PR #17 branch has not yet run CI; no pass is claimed here.


## 2027-01-01 — Safe Skill Integration v0 merged into main

- PR #17 merged: `af9a53e2a82f87e59b6059ce12413631733b02dbfa547bf9131e3158cf581a09`.
- Full PR CI `53145868216`: 392/392 tests on Python 3.14; Python 3.11–3.14 green; setup, doctor, runtime platform detection and TUI smoke test passed in all four jobs.
- Post-merge main push CI `53145975026`: success Python 3.11–3.14.
- Fixed front matter validation for blank requested_capabilities, Russian approval-bypass matching, proposal status classification, lifecycle test fixtures, durable import/legacy inbox audit and immutable EventRecord MappingProxy payload handling.
- The original PR #18 branch diverged from main and its CI remained failing. Do not merge it directly.
- Additional strict Skill CLI validation, control-character rejection and durable import marker hardening were transferred to `agent/gpt6/skill-integration-hardening-v0` based on current main. Await its full CI before opening/merging the follow-up PR.


## 2027-01-01 — Computer Observation v0 implementation

- Started `agent/gpt6/computer-observation-v0` from main HEAD `68f01cc6e757668cb4bd8581f57deb47355ca55e81eacb49530f02452ab84870`.
- Added typed desktop environment/capability/snapshot/window models and shared read-only host/session detection.
- Added Kali X11 bounded metadata enumeration through optional python-xlib, Wayland consent/capability reporting without portal calls, and macOS non-prompting permission checks plus CoreGraphics window metadata.
- Added `main.py desktop status` and `main.py desktop observe`.
- Input, window mutation and pixel capture remain disabled by policy. No permissions are requested and no package installation is performed.
- Full CI validation is pending; mocks are used so CI does not need a graphical session.


## 2027-01-01 — Продуктовые приоритеты закреплены (PR #23)
- Добавлен `docs/PRIORITIES.md`: P0 — потоковое русскоязычное мышление и кооперация специализированных агентов; P1 — Agent Factory и собственное reasoning; P2 — Computer Control.
- PR #23 merged: `6a61b846832a1af3e1ed5d0aa84606e76425865a816f7985a165823ec4f1e952`.
- PR CI `53150613094`: success.

## 2027-01-01 — Жизненный цикл агента в русском live stream (PR #24)
- AgentRuntime теперь публикует durable `agent.execution_started` до запуска reasoning и terminal outcome после фиксации результата.
- TUI отображает агент, версию, статус и output hash; ошибки также идут в live callback.
- Сохранена идемпотентность повторного выполнения; проверены успешный и неуспешный потоки.
- PR #24 merged: `5728af5941062b0946b22b1c39c2f9c8be922a185ae4660cc105a1e699c93bcb`.
- PR CI `53151088253`: Python 3.11–3.14 success; post-merge main CI `53151177011`: success.

## 2027-01-01 — Multi-agent workflow coordinator v0 (PR #25)
- Добавлен bounded declarative DAG до 16 шагов с детерминированной топологической сортировкой и последовательным исполнением.
- Добавлены явные зависимости и `$workflow_ref` для передачи outputs только от объявленных зависимостей.
- В workflow start фиксируются активные agent versions, candidate IDs и spec SHA-256; изменение версии блокирует продолжение.
- Реализованы durable workflow/step events, русский live stream, provenance handoff, idempotency и восстановление завершённых шагов.
- Output contract validation явно не считается независимой проверкой (`verification_independent=false`).
- Добавлен CLI `python main.py agents coordinate workflow.json` и `docs/AGENT_WORKFLOW_V0.md`.
- PR #25 merged: `b8861a3f3c336ca8440f2d88f06b240d988e25176dd20f7a64008e26704e1cc9`.
- PR CI `53152601341`: Python 3.11–3.14 success; push CI `53152594502`: success; post-merge main CI `53152735363`: success.
- Next: Independent Agent Verification v0. See `docs/NEXT_TASK.md`.


## 2027-01-01 — Independent rational verifier capability (PR #27)
- Добавлена закрытая capability `math.verify_rational` на отдельном `fractions.Fraction` oracle.
- Результат содержит verdict passed/failed/inconclusive, checked output SHA-256, method ID и evidence.
- Разделены статус исполнения verifier и verdict проверяемого утверждения: capability может корректно исполниться и вернуть failed/inconclusive, не маскируя его как passed.
- Независимые VerificationRecord, provenance и durable event сохраняются.
- PR #27 merged: `7467b81d51295386c36c96a9450d90ce6a4a9136809e56fb5566029313463519`; PR/push/post-merge CI success.

## 2027-01-01 — Обязательный independent verifier gate (PR #28)
- Добавлены workflow roles executor/verifier, `requires_verification` и `verifies`.
- Обязательный executor требует ровно одного отдельного verifier с отдельной agent identity/version/candidate и непересекающимся набором capabilities.
- Downstream шаги обязаны зависеть от verifier; ссылки `$meta` позволяют передавать точный output hash.
- Координатор проверяет verdict, checked hash, evidence и method ID; сохраняет VerificationRecord и provenance.
- Только passed открывает downstream; failed/inconclusive/malformed evidence блокируют workflow.
- Русский TUI показывает verifier, verdict, hash и evidence.
- Добавлены тесты на успех, failed/inconclusive, wrong hash, self-verification, отсутствующий verifier/gate, idempotent replay и stream.
- PR #28 merged: `39439fa265a93d661a17526acdacfec216241f87ccf6a1b4b776a92dba7f9764`.
- PR CI `53155890859`, push CI `53155888788`, post-merge main CI `53155969631`: success Python 3.11–3.14.
- Next: Agent Planner & Explicit Approval Gate v0. См. `docs/NEXT_TASK.md`.


## 2027-01-01 — Agent Planner & Explicit Approval Gate v0 (PR #30)
- Добавлен deterministic typed planner для recipe math.evaluate; свободный natural-language decomposition не имитируется, LLM не используется.
- Planner выбирает только ACTIVE candidates по declared capabilities, input/output contracts, autonomy level и deterministic tie-break.
- По умолчанию строится executor + отдельный math.verify_rational verifier; missing candidates дают рекомендацию, но не создаются/активируются автоматически.
- Proposal lifecycle: proposed, blocked, approved, rejected, cancelled, running, completed, failed. Approval/rejection/cancellation имеют durable events и provenance.
- Plan hash включает exact agent_pins (candidate ID, version, spec SHA-256, capability IDs). Pins проверяются при approval и непосредственно перед запуском; Coordinator повторно проверяет их до workflow start.
- Исполнение proposal заблокировано до explicit approval, привязанного к тому же plan hash.
- Добавлены русскоязычные события реального подбора: scan started, candidate contract checks, agent selection, DAG built, proposal/approval/execution.
- CLI: agents plan, show-plan, approve-plan, reject-plan, cancel-plan, execute-plan.
- Добавлены reference agent specs, typed task request, docs и тесты выбора, contract mismatch, version drift, approval, cancellation boundary, replay/resume/idempotency и CLI.
- PR #30 squash-merged: 39ab98977e08c1f283f1b3f188e3e40c80fbd8a9c946f58fc02c768d89033dd0.
- PR CI 53158005715, push CI 53158003555, post-merge main CI 53158080740: success Python 3.11–3.14.
- Next: Independent STOP & Workflow Cancellation v0.


## 2027-01-01 — Independent STOP & Workflow Cancellation v0 (PR #32)
- Добавлен thread-safe CancellationToken и независимый durable StopController поверх SQLite/DurableEventBus.
- STOP request фиксируется как agent.workflow_stop_requested с provenance типа user_input; повторный запрос идемпотентен, запрос после terminal event отклоняется.
- AgentCoordinator проверяет STOP до workflow start, перед шагами и перед terminal commit; STOP/terminal success/failure сериализованы транзакцией.
- Завершённые outputs сохраняются; все незапущенные workflow steps получают agent.workflow_step_cancelled и статус cancelled.
- AgentRuntime передаёт token в ReasoningEngine; ReasoningEngine фиксирует cancelled operations и TaskStatus.CANCELLED.
- AgentPlanner.cancel для RUNNING proposal делегирует STOP; terminal proposal event — agent.plan_execution_cancelled.
- CLI: Ctrl+C/SIGTERM для execute-plan и coordinate, agents stop <workflow_id>; TUI: stop <workflow_id> и Ctrl+C для reasoning.
- Stream callbacks стали presentation-only и не могут заблокировать STOP при исключении renderer.
- SQLite schema v3: миграция operations.status для cancelled records.
- Добавлены тесты stop-before-start, между executor/verifier, terminal race, callback failure, idempotency, fail-closed token, reasoning cancellation и schema migration.
- PR #32 squash-merged: 2643fa16f85200f8835cc6a1f7dde519f9d07cb2ae3469bf079c4380186a33f6.
- PR CI 53161362632, push CI 53161357760, post-merge main CI 53161505987: success Python 3.11–3.14; Python 3.14 — 449 tests.
- Next: Deterministic Reasoning Recipes & Independent Verifier Coverage v0.


## 2027-01-01 — Durable hypotheses and reasoning branches v0 (PR #36)

- Создан `origin/core/hypotheses.py`: HypothesisManager, immutable read models, lifecycle validation и восстановление состояния из durable event history.
- Гипотезы и ветви используют существующие TaskRuntime, SQLite-backed DurableEventBus и ProvenanceRecord; отдельная БД/schema migration не добавлялась.
- Добавлены русские события создания и смены статуса гипотез/ветвей; renderer показывает ID, тезис/условие, статус и причину.
- TaskRuntime trace теперь разрешает provenance, связанный с event records.
- Добавлены тесты lifecycle, запрещённых переходов, изоляции между задачами, provenance и русского потока.
- PR #36: https://github.com/alexalxandrov/AI/pull/36; branch commit `fa66abe928ca43d0bdcdd76dbd3cc23dd958f584ef6d216495b8548e7fc9c596`.
- Push workflow #53171299724: success Python 3.11–3.14; 465 unit tests на каждой версии, bootstrap setup, doctor, platform detection и TUI smoke test — success.
- Ограничение: recipes/Planner/Coordinator пока не интегрированы с HypothesisManager автоматически. Следующий P0 этап — привязать объекты к реальным точкам ветвления и агентным handoffs без имитации reasoning.


## 2027-01-01 — P0: связать durable hypotheses с независимой проверкой AgentCoordinator

- Проверен канонический main: `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`; PR #35 и #36 уже включены. Открытые PR #21/#22 имеют устаревшие базы и не имеют CI runs на текущих head-коммитах; прямое слияние отложено.
- Создана ветка `agent/gpt6/p0-hypothesis-workflow-integration-v1` непосредственно от актуального main.
- `HypothesisManager` расширен поддержкой проверяемых parent provenance IDs при создании гипотезы и при переходах гипотез/ветвей.
- `AgentCoordinator` создаёт deterministic hypothesis/branch только после фактического успешного executor результата, если шаг требует independent verifier.
- Гипотеза наследует provenance реального agent execution и reasoning operations; итоговый переход ссылается на provenance независимой VerificationRecord.
- Verifier verdict переводит гипотезу и ветвь в supported/rejected/inconclusive. Workflow failure/STOP до verdict reconciles незавершённую проверку в inconclusive.
- Durable coordinator event связывает workflow step, task, execution, output SHA-256, hypothesis ID и branch ID; Russian reasoning stream получил отдельную метку.
- Добавлены тестовые assertions для успешного, failed, inconclusive и malformed-hash сценариев, включая provenance lineage.
- Синхронизированы NEXT_TASK.md и PROJECT_STATE.md с фактическим main HEAD и текущей веткой.
- Коммиты ветки на момент записи: HypothesisManager `0e877c31b8524e954b15cc7a0fff486fac5b8b39d0df494487a1a93150584c1a`; Coordinator `ef4aeb2e1cfc2c1536f6ef9715abbc241c72d8ea2215a238067085d37351f9a6`; Russian renderer `5f9961315e0ac0ed9c251fdcf5536a8596c26fd1c1188b2e73ad71ebd5256e97`; coordinator tests `16351a818e53d80d57a42c46266a69767069f817245039b9953a8ab0e79f601c`.
- PR CI #53175554927 и push CI #53175551176 завершились success на Python 3.11–3.14; во всех четырёх jobs прошли 465 unit tests, setup, diagnostics, platform detection и TUI smoke. Исправления после первых неуспешных запусков: идемпотентная публикация workflow↔hypothesis link event и сохранение полей verifier в русском renderer.


## 2027-01-01 — Синхронизация репозитория после PR #37

- Повторно проверена каноническая ветка `main`: HEAD `1d50beae2cd0981350a8b5646356f09887951f775da8c9aa0524bbb09eef44ce`. Post-merge Actions run #53189129843 завершился со статусом success.
- Проверен полный список PR: до сверки открыты были только #21 и #22; после их закрытия список открытых PR пуст.
- PR #22 закрыт как superseded. Строгая проверка Skill уже реализована в main: экспорт `REQUIRED_SKILL_SECTIONS`, команда `skills validate` с JSON-отчётом и ненулевым exit code при пропущенных разделах, отклонение ASCII control characters/DEL и тесты. Старые изменения не переносились поверх более новой реализации. Историческая matrix run #53146828397 была красной на Python 3.11–3.14.
- PR #21 закрыт как superseded. Актуальный main уже содержит read-only `origin.desktop` adapters, capability reporting, CLI и тесты. Старая ветка дублировала и перезаписывала более новую модель/API; matrix run #53148389805 была красной на Python 3.11–3.14, включая два macOS degraded-snapshot теста.
- История и ветки обоих PR сохранены. Возможные уникальные идеи #21 (пассивная проверка Wayland Portal / расширенные snapshot metadata) не потеряны и могут быть оценены отдельно после P0/P1; автоматического переноса непроверенного кода не делалось.
- `docs/PROJECT_STATE.md`, `HANDOFF.md` и `docs/NEXT_TASK.md` синхронизированы с PR #37, текущим main HEAD и оставшимися P0 требованиями.
- Следующая реализация по-прежнему P0: реальные algorithmic branch points, branch-level evidence/pruning reasons, расширение recipes и независимых verifier, bounded/inconclusive tests и STOP-at-each-handoff coverage. P2 Computer Control не повышается в приоритете.


## 2027-01-01 — P0: durable truth-table assignment branches (branch pending CI)

- Создана ветка `agent/gpt6/p0-branch-evidence-stream-v1` от main `49196cf05e5cd37e3d77fef75ac81b2750a918526db4f8e914c259abf86fa3f3`.
- `HypothesisManager.record_branch_evidence` добавляет append-only evidence event, deterministic evidence ID, bounded JSON (8 KiB) и provenance lineage; одинаковая запись идемпотентна, в том числе после terminal status.
- `AgentCoordinator` создаёт durable child branch для каждой реальной строки truth table (до 256), связывает assignment/value с executor provenance; независимый verifier определяет supported/rejected, а failed/inconclusive оставляет ветви inconclusive.
- Для таблиц больше 256 строк создаётся явная inconclusive trace-limit ветвь; неотображённые назначения не выдаются за обработанные.
- Русский TUI получил событие `reasoning.branch_evidence_recorded` и отображение evidence kind/decision/ID.
- Добавлены тесты idempotency/provenance HypothesisManager и integration test для Planner→executor→verifier с контрпримером.
- Статус на момент записи: код и тесты подготовлены, GitHub Actions ещё не запускались; результаты тестов не заявляются. Следующий шаг — PR CI, анализ всех failures и только после успеха проверка merge.


## 2027-01-01 — P0: Graph/Horn algorithmic branch evidence v1 (implementation prepared; CI pending)

- Создана ветка agent/gpt6/p0-graph-horn-branch-evidence-v1 от main 1e2f4eb8ad07a820422f2def753a769544f6f601ef88623abd7233ce40227b35; PR #40 и post-merge CI #53199675664 подтверждены успешно до начала этой работы.
- Graph search records real frontier queued, pruned and stale decisions with bounded candidate/incumbent path certificates. The independent graph auditor recalculates edge costs and verifies each local route comparison.
- Horn forward chaining records every actual premise/fact matching attempt, including bindings and mismatch reason. A separate reference unifier replays deterministic rounds and validates exact trace prefix and omitted count.
- AgentCoordinator maps real graph/Horn trace rows to durable child branches, stores executor provenance and adds verifier provenance to final transitions. Passed results map accepted/matched alternatives to supported and discarded/no-match alternatives to pruned; failed/inconclusive workflows do not confirm them. Trace overflows use one explicit inconclusive branch.
- Both trace families are bounded to 128 records, 4 KiB per record and 64 KiB total; counters retain the real total and the number omitted.
- Added unit and integration tests for queue/prune/stale records, Horn match/no-match reasons, independent tamper rejection, trace overflow and planner/executor/verifier branch lifecycle.
- Russian TUI translates graph/Horn decision and reason codes into readable Russian labels. NEXT_TASK.md, PROJECT_STATE.md and HANDOFF.md updated for the new P0 increment.
- Status at this log entry: changes prepared as a branch tree; no branch CI run has started, and no test result for this increment is claimed.



## 2027-01-01 — P0 hardening: STOP handoff and fail-closed reconciliation (CI pending)

- Push CI #53202378445 для базового graph/Horn trace implementation завершился success на Python 3.11–3.14; прошли unit tests, bootstrap, diagnostics, platform detection и TUI smoke.
- Добавлен integration test для STOP непосредственно после durable executor completion, до старта verifier: graph/Horn child branches должны остаться inconclusive; повторная reconciliation не создаёт дубликаты evidence.
- Reconciliation теперь не пропускает malformed executor identity/output SHA-256, несколько terminal verifier events для одного target, несогласованный event type/verdict, несовпадающий checked_output_sha256, пустое/malformed verifier evidence/method ID и отсутствие independent verifier provenance — всё переводится в fail-closed AgentWorkflowError.
- Новый hardening commit ещё не создан и CI для него не запускался; не заявлять эти тесты пройденными до Actions.

- Первый hardening CI #53203200189 завершился failure только в новом negative test: тест публиковал workflow event со ссылкой на несуществующий task ID, и SQLite корректно отклоняла FK. Исправлено: fixture теперь создаёт TaskEnvelope через TaskRuntime.submit_task перед публикацией события. Все четыре matrix jobs дошли до unit tests; повторный CI обязателен.


## 2027-01-01 — P0 verifier-history identity hardening

- После успешного CI #53206285978 усилена durable reconciliation: повторные completed executor events для одного step теперь отклоняются; executor plan SHA-256 обязателен и валидируется.
- Verifier event обязан совпадать по verdict/status, deterministic hypothesis/branch IDs, workflow/plan/target execution и иметь отдельные step/agent identity относительно executor.
- Добавлены отрицательные integration tests на status/identity drift и повторное использование executor identity.
- CI предыдущего инкремента: #53206285978 success на Python 3.11–3.14. Новый инкремент ожидает собственного CI; не считать его проверенным до завершения.


## 2027-01-01 — P0 verifier-history hardening CI failure and repair

- CI #53206710727 завершился failure на Python 3.11–3.14 в unit tests; bootstrap/diagnostics/platform/TUI не запускались из-за fail-fast.
- Root cause в reconciliation: expected verification status вычислялся до чтения verdict из durable event. Это ломало failed/inconclusive workflow recovery и replay завершённых workflow.
- Два corruption-теста также вызывали несуществующий SQLiteStore.replace_event; тесты должны менять сериализованный event row напрямую внутри транзакции, поскольку они моделируют повреждённую durable history.
- Fixture hypothesis/branch IDs приведены к реальному deterministic ID contract AgentCoordinator, вместо независимой UUID5-схемы.
- Исправление внесено отдельным коммитом; результат следующего CI остаётся pending и не считается проверенным.


## 2027-01-01 — P0 SQLite reopen/replay verification (implementation pending CI)

- Успешный CI #53207179686 подтвердил предыдущий hardening-коммит 427576bd400b80f63a281327c62751b2ce03b1d17dc89376898c6cd2c42f3412 на Python 3.11–3.14: unit tests, bootstrap, diagnostics, platform detection и TUI smoke.
- Следующий acceptance increment добавляет file-backed integration test для graph/Horn: успешный Planner→executor→independent verifier workflow, закрытие SQLite, открытие той же БД новым Store/Factory/Planner, integrity/FK checks и двойная reconciliation.
- Проверяются неизменность набора durable evidence IDs, отсутствие дубликатов evidence и сохранение branch terminal statuses после restart/replay.
- Добавлен negative test: contradictory terminal verifier events для одного executor target должны fail-closed.
- Эти новые тесты ещё не запускались в CI; статус — implementation pending CI.


## 2027-01-01 — P0 partial reconciliation and artifact integrity (implementation pending CI)

- Предыдущий commit \`d1de17881a16ce8bc0b53f69ed01e9abd2a0b6e68fa96a1ee4b53d2b4e49f085\` подтверждён CI #53207931712: Python 3.11–3.14, unit tests, bootstrap, diagnostics, platform detection и TUI smoke — success.
- Добавлена проверка совпадения SHA-256 сохранённого executor output с фактическим JSON artifact перед записью graph/Horn branch evidence.
- Добавлены integration/negative tests: missing verifier provenance, tampered graph artifact hash, malformed Horn trace, fault injection после частичной graph reconciliation и retry без дублирования evidence.
- Новый код и тесты ещё не запускались CI; статус — implementation pending CI. Следом проверить budgets/limit exhaustion и failure/cancellation recovery.


## 2027-01-01 — CI repair: mappingproxy serialization in malformed Horn trace test

- CI #53208766667 обнаружил один тестовый дефект: вложенные immutable output mappings представлены как mappingproxy, который стандартный json.dumps напрямую не сериализует.
- Исправлен тестовый canonical hash calculation: nested mapping-like values нормализуются в dict через JSON default handler; production coordinator logic не менялась.
- Остальные новые тесты, выполненные до ошибки, прошли на Python 3.11; полный matrix остаётся красным до повторного CI.

### P0 hardening — durable trace byte limits and SQLite cancellation replay (2027-01-02)

- CI #53210863601 подтвердил commit f4013aa2f348e02c0f6445ba9e970ad3a79604eae26caeb967d8a8b32eb03ca9: Python 3.11–3.14, unit tests, bootstrap, diagnostics, platform detection и TUI smoke завершились success.
- В AgentCoordinator добавлена повторная проверка byte budgets при чтении durable Graph/Horn trace: не более 4 KiB на запись и 64 KiB на семейство трассы. Oversized persisted evidence теперь fail-closed до создания/перехода дочерних ветвей.
- Добавлены integration cases на 140 решений Graph/Horn: сохраняется bounded prefix из 128 решений, counters учитывают пропущенные решения, отдельная limit-ветвь остаётся inconclusive, обычные ветви получают terminal status только после passed verifier.
- Добавлен негативный тест на чрезмерный размер durable trace record; добавлена явная проверка max_expansions в Graph limits.
- STOP recovery test переведён на file-backed SQLite: после cancellation база закрывается/открывается заново, AgentPlanner восстанавливается, повторный execute возвращает duplicate CANCELLED, evidence IDs и branch statuses не меняются.
- Реализация и новые тесты этого инкремента ожидают отдельный CI; P0 не закрыт. Следом — aggregate-byte corruption test, mid-flight process interruption/recovery и end-to-end failure/operation-budget cases.

## 2027-01-02 — Исправление тестовой конфигурации P0 trace limits

- CI #53276962879 выявил ошибку новой интеграционной fixture: она выставляла max_input_bytes/max_output_bytes = 500000, что превышает Agent Factory contract limit 65536.
- Production-код не менялся; fixture приведена к опубликованным лимитам 64 KiB. Оба тестовых сценария (Graph и Horn) должны работать в штатном runtime budget.
- Следующий CI обязателен; предыдущий run завершился failure на подготовке agent spec, новые trace/restart сценарии не были выполнены. Не считать инкремент проверенным.

## 2027-01-02 — Упрощение trace-limit integration fixture

- CI #53277196824 прошёл первичную загрузку агентов, но два новых workflow завершились FAILED вместо ожидаемого SUCCEEDED.
- Исходная fixture на 140 фактов с derivations и длинными graph identifiers проверяла одновременно trace overflow и размер результата; это создавало избыточное давление на контрактные budgets 64 KiB.
- Fixture сокращена до 129 решений — минимального значения, превышающего detail cap 128. Graph использует короткие identifiers; Horn — 129 фактов, не совпадающих с одним premise, без derivations. Так отдельно проверяется 128 реальных trace records и одна limit omission.
- Assertion дополнена выводом workflow/step error для точной диагностики при следующем отказе. Production code и AgentFactory budgets не менялись.
- Следующий CI обязателен; P0 не считается проверенным до него.


## 2027-01-02 — Диагностика trace-limit CI и согласование ограничений Agent Factory

- CI #53277536221 завершился failure во всех четырёх Python jobs; все 491 тест были выполнены, упали только два подслучая нового Graph/Horn trace-limit integration test.
- Graph output достигал 2048-node contract validation cap до завершения проверки 128 подробных решений. Увеличен только конечный cap JSON contract validation до 4096 узлов; максимальная глубина 16, предел входа 65 536 bytes и остальные runtime budgets не меняются. Добавлен отрицательный тест, подтверждающий fail-closed при превышении нового конечного cap.
- Horn fixture превышала 65 536-byte output budget из-за 129 исходных фактов, которые повторно представлены в initial_facts и facts, плюс в trace. Fixture заменена на один ground fact и 129 различных правил с несовпадающей premise: сохраняются 129 реальных matcher attempts и проверка 128 подробных записей + одного omission, но исключается дублирование фактов.
- Новые изменения ожидают CI. До его успеха trace-limit и SQLite cancellation replay не считаются проверенными.


## 2027-01-02 — Повторная корректировка конечного validation complexity budget

- CI #53278161490 показал, что 4096 узлов всё ещё недостаточно для валидного полного bounded trace: Graph достиг предела на записи 125, Horn — на записи 94. Оба интеграционных сценария были остановлены валидатором до reconciliation.
- Поднят только конечный JSON contract validation node budget с 4096 до 8192. Максимальная глубина 16, input/output byte budgets Agent Factory, лимиты 128 trace records / 4 KiB per record / 64 KiB aggregate и лимиты поиска не меняются.
- Отрицательный тест теперь проверяет отказ при 8193 validation nodes и размере JSON payload ниже 65 536 bytes.
- Следующий CI обязателен; предыдущая версия не прошла и trace/restart path остаётся implementation pending CI.


## 2027-01-02 — Уплотнение Horn verifier fixture в пределах 64 KiB

- CI #53278454908 подтвердил прохождение Graph trace-limit сценария; единственный оставшийся failure — Horn verifier получил исходный запрос плюс claimed executor output и превысил input byte budget 65 536.
- Причина: один факт + 129 правил компактен в output, но список правил дублируется в исходных verifier inputs. Fixture заменена на девять минимальных фактов и одно правило с 16 несовпадающими premises: 16 × 9 = 144 реальных попытки сопоставления, 128 записей трассы и 16 omissions.
- Расчёт canonical JSON fixture: executor output около 46,4 KiB; verifier inputs вместе с claimed output и hash около 47,4 KiB. Production byte budgets и trace limits не меняются.
- Нужен новый полный CI; предыдущий run завершился failure только в Horn verifier input budget.


## 2027-01-02 — Исправление семантики Horn trace-limit fixture

- CI #53278769778: 491 из 492 тестов прошли; единственный fail — Horn trace содержала 9 записей вместо 128. Причина: mismatch на первой premise завершал рекурсивную ветвь и не проверял следующие premises.
- Fixture заменена на 9 фактов p(x0..x8) и одно правило с premises p(?x), p(?y), q(?x). Первые две premises дают 9 + 81 успешных частичных сопоставлений; третья выполняет mismatch для 9 фактов в каждой из 81 ветви, всего ожидается 819 реальных matcher attempts. Вывод остаётся без derivations и содержит 128 detail entries + omissions.
- Добавлена проверка, что metrics.rule_match_attempts == rule_match_trace_total_count и total > 128. Input/output byte budgets не увеличиваются.
- Новый commit ожидает полного CI.


## 2027-01-02 — Atomic preflight для durable Graph/Horn trace

- После зелёного CI #53279047360 следующий hardening закрывает aggregate-byte overflow. Ранее coordinator проверял суммарный размер по ходу записи ветвей: при превышении на поздней записи могли оставаться частичные новые branches/evidence.
- Перенесена полная проверка durable trace в preflight до обращения к HypothesisManager: тип каждой строки, canonical JSON, предел 4 KiB на запись, суммарные 64 KiB и contiguous sequence проверяются для всего массива заранее.
- Добавлен Graph corruption integration test: 20 записей каждая не превышает 4 KiB, сумма превышает 64 KiB; после fail-closed reconciliation проверяется отсутствие новых evidence IDs и изменения branch statuses.
- Изменение ожидает полного CI; failure/interruption recovery и remaining budgets остаются открытыми.


## 2027-01-02 — CI repair: stale branch snapshots during reconciliation

- CI #53279448429 завершился failure: 493 tests, 13 errors; coordinator пытался выполнить переход running → running на Graph/Horn detail и cancellation branches.
- Причина: ветви читались в локальный snapshot, затем другой durable callback/replay path уже переводил запись в running до попытки transition. Coordinator полагался на устаревший объект.
- Перед переходом теперь перечитывается фактический branch status из SQLite/event history. Переход выполняется только из open; running/inconclusive принимаются как уже начатые; любые другие неожиданные pre-verification statuses fail-closed. Аналогичная защита добавлена для trace-limit branch.
- Следующий полный CI проверит fault cases; aggregate trace preflight сохраняется.


## 2027-01-02 — CI repair: preserve terminal branch replay semantics

- CI #53279695018 завершился failure после предыдущей stale-snapshot правки: повторная reconciliation уже подтверждённых supported/pruned branches была ошибочно остановлена ранней pre-verification status check.
- Оставлено безопасное перечитывание durable status перед переходом open → running; удалён только преждевременный отказ для terminal states. После append evidence существующая проверка сравнивает текущий terminal status с ожидаемым verdict: совпадающий status идемпотентно принимается, несовпадающий fail-closed. Аналогично для trace-limit branch.
- Новый полный CI обязателен; предыдущая версия не считается проверенной.


## 2027-01-02 — Fix: per-row sequence after trace preflight

- CI #53279805429 показал 11 ошибок и одну fail: один durable branch переиспользовался для всех trace records, из-за чего разные решения (supported/pruned) конфликтовали; тест находил 1 detail branch вместо 128.
- Первопричина — sequence оставался последним значением из отдельного preflight loop и не обновлялся при повторном обходе validated_rows. Теперь processing loop присваивает sequence = index для каждой строки. Добавлена явная проверка уникальности 128 detail branch IDs.
- Это также объясняет предыдущие running → running/status conflict ошибки; stale-snapshot гипотеза из промежуточного follow-up была неполной. Существующие fail-closed terminal mismatch checks сохранены.
- Требуется полный CI.


## 2027-01-02 — CI repair: isolate artifact hash mismatch from trace shape validation

- CI #53279950869 завершился failure в одном regression assertion на всех Python matrix jobs. Тест hash corruption менял sequence на 999, одновременно создавая структурно некорректный trace.
- Новый atomic preflight корректно остановил reconciliation на contiguous-sequence validation до проверки artifact SHA-256; это поведение fail-closed ожидаемо и не является дефектом production-кода.
- Исправлен тест: trace sequence остаётся корректным, изменяется только поле reason без пересчёта executor output SHA-256. Теперь test изолированно проверяет mismatch между сохранённым output и executor hash.
- Production code и runtime limits не менялись. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.


## 2027-01-02 — Process interruption recovery coverage (CI pending)

- Проверен P0 handoff: штатный STOP после executor completion уже покрыт, но не имитировал смерть процесса без workflow terminal event; существующий partial-reconciliation retry также не пересоздавал реальный partial-write state.
- Добавлен integration test для обоих алгоритмов Graph и Horn с двумя независимыми crash windows: SystemExit после durable executor completion до verifier start; затем SystemExit после первой durable branch evidence записи при уже записанном verifier verdict.
- Между каждой попыткой создаются новые SQLiteStore, AgentFactory и AgentPlanner над одним file-backed DB. После перезапуска выполняются integrity_check и foreign_key_check.
- Final replay обязан закончить approved workflow, сохранить один executor completion / один verifier completion / один verifier verdict, создать все ожидаемые evidence IDs ровно по одному, сохранить ожидаемые supported/pruned branch statuses и выдержать повторную reconciliation и terminal replay.
- Изменения пока не проверены CI. Production code и runtime budgets не менялись.


## 2027-01-02 — Coordinator failure-path and verifier disagreement tests (CI pending)

- Добавлен workflow-level fault injection для Graph: перед AgentRuntime durable outcome в executor artifact меняется только total_cost; структура и новый output SHA-256 корректны. Независимый graph.verify_shortest_path должен выдать verdict failed. Проверяются terminal workflow FAILED, failed verifier event, inconclusive child branches и отсутствие supported.
- Добавлен workflow-level AgentRuntime output-budget exhaustion: preflight sample укладывается в 256 bytes, фактический Graph trace-rich output превышает этот предел. Проверяется, что исполнитель завершает шаг FAILED, verifier не стартует и workflow не может получить terminal SUCCEEDED.
- Input/operation/output policy-level enforcement остаётся в tests/test_agent_factory.py; новый тест добавляет end-to-end проверку actual output budget через coordinator.
- Новый инкремент ожидает полного CI Python 3.11–3.14.

## 2027-01-02 — AgentRuntime mid-execution STOP and durable replay

- Добавлен workflow-level fault injection: STOP запрашивается callback-ом сразу после успешной reasoning operation, уже записанной в SQLite, но до завершения AgentRuntime и до передачи управления независимому verifier.
- Проверяется terminal workflow CANCELLED, отсутствие verifier launch и workflow completion, сохранение успешной operation record.
- После закрытия и повторного открытия file-backed SQLite новый Factory/Planner воспроизводит CANCELLED без повторного запуска; operation IDs, statuses и result hashes остаются неизменными. Дополнительно проверяются integrity_check и foreign_key_check.
- Предыдущий инкремент fc06b348 подтвердил verifier disagreement и workflow output budget exhaustion: CI #53284101214 success, Python 3.14 — 496/496 тестов, вся matrix 3.11–3.14 зелёная.
- Новый test ожидает полного CI. Следом — coordinator-level operation budget exhaustion и восстановление после failure/cancellation на всех handoff boundaries; P0 открыт.


## 2027-01-02 — исправление тестового event discriminator

- CI #53284833446 выявил не дефект runtime, а неверное предположение нового теста: capability executor публикует завершённые операции под типами событий конкретных capability, а не универсальным `reasoning.operation_completed`.
- Все четыре Python jobs падали только на assertion, что STOP callback не был вызван; 496 остальных тестов проходили в каждом job.
- Исправлен триггер fault injection: он опирается на durable payload `operation_status == succeeded`, не привязываясь к конкретному event_type. Это проверяет фактическую границу commit и сохраняет смысл сценария.
- Исправление ожидает CI; поведение production runtime не менялось.

## 2027-01-02 — P0 operation-budget enforcement (CI pending)

- AgentRuntime независимо перепроверяет max_operations по активному immutable Agent Spec после подготовки запроса и до durable agent.execution_started / вызова ReasoningEngine; добавлен тест с подменённым preparation result, который доказывает отсутствие dispatch и task side effects.
- AgentCoordinator preflight-проверяет лимит каждой операции шага относительно pinned active agent до workflow start, включая replay/resume.
- Добавлен общий hard cap 64 reasoning operations на весь workflow DAG (сумма всех steps), проверяемый при нормализации до любых durable workflow events.
- Добавлены тесты превышения step budget и aggregate workflow budget; ожидается полный CI Python 3.11–3.14. P0 остаётся открытым до проверки CI и следующих failure/cancellation recovery cases.


## 2027-01-02 — Failed workflow terminal replay after output-budget rejection (CI pending)

- Расширен Graph workflow integration test: реальный reasoning execution успешно фиксирует операции, но Agent Spec отклоняет trace-rich output по max_output_bytes до verifier handoff.
- Проверяется, что durable operation IDs/status/result_hash остаются неизменными после закрытия SQLite и создания новых Store/Factory/Planner.
- Повторное выполнение approved proposal обязано вернуть duplicate terminal FAILED с тем же workflow event, тем же execution ID/task ID и без новых workflow/execution events.
- Проверяются единичные execution-start/output-contract-failure events и SQLite integrity/foreign-key checks до и после replay.
- Production code и budgets не менялись. Новый тест ожидает полного CI Python 3.11–3.14.


## 2027-01-02 — Test patch placement correction

- Diff review обнаружил, что повторяющийся assertion anchor первоначально поместил FAILED replay assertions в соседний verifier-disagreement test.
- Блок перенесён внутрь output-budget recovery test; production code не менялся. Повторный полный CI обязателен.


## 2027-01-02 — Verifier-disagreement FAILED replay after SQLite restart (CI pending)

- Расширен Graph verifier-disagreement integration test: математически ложный, но structurally-valid executor output с согласованным SHA-256 отклоняется независимым verifier; workflow terminal FAILED.
- После перезапуска file-backed SQLite новые Store/Factory/Planner должны восстановить тот же FAILED verdict как duplicate.
- Сверяются executor/verifier execution IDs, task IDs, все durable OperationRecord IDs/status/result_hash, event IDs, evidence IDs и inconclusive branch statuses; verifier failed event остаётся ровно один.
- Проверяются integrity_check и foreign_key_check до и после replay. Production code и budgets не менялись.
- Ожидается полный CI Python 3.11–3.14.


## 2027-01-02 — CI repair: verifier workflow-step status in failure replay test

- CI #53286741131 выявил неверное ожидание теста: execution самого verifier завершился успешно на уровне AgentRuntime, но coordinator корректно завершил его workflow step со статусом failed, потому что независимый verdict отклонил executor result.
- Исправлено только ожидание теста и документирование причины; snapshot/replay критерии и production code не менялись.
- Требуется повторный полный CI Python 3.11–3.14.


## 2027-01-02 — CI repair: branch status snapshots use string values

- CI #53286886153 завершился failure на всех четырёх Python jobs с единственной ошибкой нового verifier-disagreement replay test: HypothesisBranch.status уже является строкой; тест ошибочно обращался к .value при построении двух snapshots.
- В обоих местах snapshot/replay сравнения используется строковый item.status напрямую. OperationRecord.status остаётся enum и намеренно сохраняется как status.value.
- Все 500 tests в каждом job дошли до тестового assertion; production code не менялся. Требуется повторный полный CI Python 3.11–3.14.

## 2027-01-02 — AgentRuntime execution failure and SQLite terminal replay (CI pending)

- Добавлен интеграционный approved workflow с реальной ошибкой вычисления `1/0` внутри ReasoningEngine.
- Проверяются durable `reasoning.operation_failed`, ровно один `agent.execution_failed`, terminal `agent.workflow_failed` и отсутствие verifier start/completion.
- После SQLite restart с новыми Store/Factory/Planner terminal replay обязан быть duplicate FAILED и сохранить execution/task identity, operation IDs/status/result_hash и event IDs.
- Проверяются SQLite integrity_check и foreign_key_check до и после replay.
- Изменения тестовые и документационные; production code и runtime budgets не менялись. Полный CI Python 3.11–3.14 обязателен.

## 2027-01-02 — CI repair: inject failure after planner approval

- CI #53292717873 завершился failure на всех Python 3.11–3.14: `1/0` не проходит контрактный preflight Planner, поэтому proposal имеет статус BLOCKED и ReasoningEngine не запускается.
- Тест изменён на корректный `2+2`, который проходит proposal и explicit approval.
- Только на время `execute_approved` подменяется существующий capability-dispatch `_run_capability` с детерминированным `ZeroDivisionError`. Ошибка возникает внутри цикла ReasoningEngine, который сохраняет `OperationRecord(FAILED)`, `reasoning.operation_failed`, переводит task в FAILED и выдаёт `ReasoningExecutionError`; AgentRuntime фиксирует `agent.execution_failed`.
- SQLite restart/replay assertions остаются без ослабления. Production code и budgets не меняются. Новый полный CI обязателен; P0 остаётся открытым.

### CI repair — restore agent fixtures after SQLite replacement (2027-01-02)

CI #53293107089 выявил, что execution-failure test закрывал `:memory:` Store, создавал новую file-backed SQLite и новый AgentFactory, но не переносил/не активировал в новой БД executor и verifier. Поэтому Planner корректно возвращал BLOCKED. Тест теперь повторно создаёт и активирует оба fixture-агента после открытия новой БД, сохраняя исходный сценарий approved execution-time fault injection и durable FAILED replay. Production code и budgets не меняются; требуется полный CI Python 3.11–3.14. P0 остаётся открытым.


### P0 STOP terminal-failure boundary coverage (2027-01-02)

Расширен StopController regression test: поздний STOP должен отклоняться не только после `agent.workflow_completed`, но и после durable `agent.workflow_failed`. Это дополняет проверку идемпотентного STOP и защищает terminal ordering от переопределения уже зафиксированного failure. Это проверка отказа после terminal commit, не полноценный конкурентный stress test; production code не менялся. Полный CI Python 3.11–3.14 обязателен; P0 остаётся открытым.

### P0 STOP vs terminal workflow failure race (2027-01-02)

Добавлен coordinator-level deterministic race regression: callback получает уже durable `agent.workflow_step_failed`, запрашивает внешний STOP до входа в `_finish_failed` и его terminal transaction. Ожидается, что STOP выигрывает: workflow получает ровно один `agent.workflow_cancelled`, а `agent.workflow_failed` не публикуется. Это проверяет ordering на реальной границе coordinator/event bus; это не многопоточный stress test и не заменяет отдельную SQLite concurrency проверку. Production code не менялся. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

CI follow-up (2027-01-02): первый прогон нового теста выявил ошибку самого тестового модуля — отсутствовал импорт `StopController` (`NameError`), одинаково на Python 3.11–3.14. Добавлен явный импорт из `origin.core.cancellation`; логика теста и production code не менялись. Требуется повторный полный CI.


## 2027-01-02 — P0 concurrent STOP requests across SQLite connections

- Добавлен многопоточный regression test: два независимых SQLiteStore connection стартуют `StopController.request_stop` одновременно через Barrier.
- Контракт: оба caller получают accepted, ровно один результат отмечен duplicate, event ID одинаковый, в event log только одна STOP-запись и одна provenance-ссылка.
- После гонки проверяются SQLite integrity_check и foreign_key_check.
- Это проверяет сериализуемость и идемпотентность параллельных STOP requests между отдельными SQLite connections; это не заявляется как STOP-vs-terminal commit race.
- Production code и runtime budgets не менялись. Требуется полный CI Python 3.11–3.14.


## 2027-01-02 — P0 STOP/terminal commit serialization across connections

- Добавлен coordinator-level threaded test с file-backed SQLite и двумя независимыми Store connections.
- Coordinator приостанавливается внутри terminal-success transaction после получения SQLite write lock; отдельный поток запрашивает STOP через второй connection.
- После release ожидается ровно один `agent.workflow_completed`; STOP должен быть отклонён как опоздавший, без `agent.workflow_stop_requested`.
- Проверяются terminal event cardinality, SQLite integrity и foreign keys.
- Вместе с STOP-before-terminal test и concurrent duplicate STOP test покрыты обе стороны commit ordering и конкурентная идемпотентность.
- Production code не менялся; полный CI Python 3.11–3.14 обязателен.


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

## 2027-01-02 — STOP during partial Graph/Horn reconciliation (CI pending)

- Добавлен Graph/Horn integration regression: после durable independent verifier verdict первая branch-evidence запись коммитится, затем фиксируется STOP и имитируется потеря процесса до завершения reconciliation.
- После SQLite close/reopen новые Store/Factory/Planner должны восстановить CANCELLED terminal, завершить reconciliation уже подтверждённого verdict без дублирования evidence, сохранить один executor completion и один verifier verdict, не публиковать workflow_completed.
- Проверяются точное число evidence/trace records, уникальность evidence IDs, supported/pruned branch mapping, SQLite integrity и foreign keys, а также duplicate terminal replay.
- Production code и runtime budgets не менялись. Полный CI Python 3.11–3.14 обязателен; P0 остаётся открытым.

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

## 2027-01-02 — Graph/Horn algorithmic budget failure replay

- Расширен coordinator-level тест исчерпания Graph `max_expansions` и Horn `max_rule_matches`: каждый сценарий теперь использует file-backed SQLite и после durable FAILED выполняет close/reopen с новым Store/Factory/Planner.
- Replay обязан вернуть тот же terminal FAILED как duplicate; task/execution/workflow event IDs и OperationRecord IDs/status/result_hash не меняются; verifier не запускается повторно и не появляется; SQLite integrity и foreign-key checks остаются чистыми.
- Изменение тестовое и документационное; production code и лимиты не меняются. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.


## 2027-01-02 — Horn trace byte-budget symmetry

- Добавлены отдельные negative cases для Horn `rule_match_trace`: одна запись больше 4 KiB и суммарный trace больше 64 KiB при каждой записи меньше 4 KiB.
- В обоих случаях executor output и verifier checked hash согласованно пересчитываются, чтобы тест дошёл именно до byte-budget validator; затем проверяется fail-closed отказ без изменения durable evidence IDs и branch lifecycle snapshots.
- Дополняет существующие Graph byte-budget cases и проверяет одинаковую защиту двух семейств trace. Изменение тестовое/документационное; production code не меняется. Требуется полный CI Python 3.11–3.14; P0 остаётся открытым.

## 2027-01-02 — verifier event/provenance binding

- При replay coordinator сверяет единственную provenance-запись независимой проверки с EventRecord.provenance_ids; отсутствие ссылки или ссылка на другую запись приводит к fail-closed.
- Проверяется, что provenance результата проверки сохраняет причинные ссылки на последнюю запись executor step и отдельного verifier execution, а verifier output SHA-256 и ключевые details совпадают с durable verifier event.
- Добавлен regression test: удаление provenance link из verifier event не должно менять branch statuses или evidence IDs.
- Production change и test требуют полного CI Python 3.11–3.14; P0 остаётся открытым.


## 2027-01-02 — Graph/Horn shared bounded trace validation

- CI #53318589509 (run #910) completed successfully on Python 3.11–3.14 for commit `0af15520c61b5a1f8de7a62024a2e4e20c545202bdfbd6a7ffd0ee7d62f43626`.
- CI #53319465467 (run #911) completed successfully on Python 3.11–3.14 for commit `f6dd94a2a489c07a229bdcc82c13f3038afe86644a562f8187910c6ce5421742`.
- The bounded trace structural, size, sequence and Graph/Horn semantic checks are now shared by replay preflight and durable branch/evidence synchronization. No runtime budgets changed.

## 2027-01-02 — Fail-closed workflow terminal history (CI pending)

- Added one terminal-history query shared by Coordinator and StopController. More than one durable terminal event is rejected; replay no longer selects the latest event from contradictory history.
- Coordinator validates terminal history before replay side effects and rechecks it inside success, failure and cancellation commit transactions.
- Added regressions for contradictory completed/failed durable events: replay must not mutate branch statuses or evidence IDs, and StopController must refuse STOP processing for inconsistent terminal history.
- Production and test changes require full CI Python 3.11–3.14. P0 remains open.
