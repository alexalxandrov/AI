# Следующая задача ORIGIN

## P0 — Deterministic Reasoning Recipes & Independent Verifier Coverage v0

### Зачем

Базовое reasoning-ядро, multi-agent coordinator, отдельный verifier gate, Agent Planner и независимый STOP уже интегрированы. Следующий шаг — превратить существующие математические и логические механизмы в полноценные typed recipes, которые Planner может предложить, Coordinator — выполнить командой специализированных агентов, а независимый verifier — проверить отдельным методом.

Главный пользовательский результат: ORIGIN должен не просто выдавать ответ, а показывать на русском языке реальный поток решения — какие подзадачи созданы, какие агенты выбраны, какие ветви/гипотезы проверяются, что подтверждено, что отвергнуто и почему.

### Исходная база

- Проверенный main HEAD перед текущей задачей: `49196cf05e5cd37e3d77fef75ac81b2750a918526db4f8e914c259abf86fa3f3` (PR #39; post-merge CI #53195706109 success).
- PR #23–#32, #35, #36 и #37 включены в main.
- PR #35 добавил deterministic typed reasoning recipe compiler и executor/verifier DAG; merge commit `7f679c3a73f1246dfd91dbf5d393b728dcb22e4db026986aa1437c083a912e04`.
- PR #36 добавил durable hypotheses/branches и русский renderer; merge commit `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`.
- PR #37 интегрировал HypothesisManager с AgentCoordinator: успешные executor outputs с обязательной независимой проверкой создают hypothesis/branch с provenance; verdict passed/failed/inconclusive определяет lifecycle outcome. Merge commit / текущий main HEAD `1d50beae2cd0981350a8b5646356f09887951f775da8c9aa0524bbb09eef44ce`; post-merge CI #53189129843 success.
- PR #36 push CI #53171299724: success Python 3.11–3.14, 465 unit tests per interpreter, setup/doctor/platform/TUI smoke success.
- Agent Planner и explicit approval: docs/AGENT_PLANNER_V0.md.
- Multi-agent workflow и independent verifier gate: docs/AGENT_WORKFLOW_V0.md.
- Независимый STOP: docs/INDEPENDENT_STOP_V0.md.
- Продуктовые приоритеты: docs/PRIORITIES.md.

### Область реализации

1. **Equations recipe**
   - Typed input: выражение/уравнение, область допустимых значений и переменные.
   - Использовать существующие exact/symbolic equation capabilities.
   - Отдельный verifier проверяет подстановкой в исходное уравнение, domain restrictions и отсутствие посторонних корней.
   - Рациональная арифметика остаётся точной; округление — только presentation layer.

2. **Propositional logic recipe**
   - Typed input: формула, набор переменных и требуемая задача (satisfiable, tautology, entailment).
   - Executor строит доказательство/контрпример существующим логическим механизмом.
   - Independent verifier использует отдельный алгоритм, например исчерпывающую таблицу истинности для ограниченного числа переменных или независимую проверку доказательства.
   - При превышении лимитов задача должна завершаться bounded/inconclusive, а не зависать.

3. **Horn deduction recipe**
   - Typed input: факты, Horn rules и целевые утверждения.
   - Executor выдаёт closure/fixpoint и proof chain.
   - Independent verifier повторно проверяет применимость каждого правила, closure и отсутствие недопустимых выводов независимой реализацией.

4. **Graph search recipe**
   - Typed input: вершины, рёбра, веса, start/goal и ограничения.
   - Executor возвращает путь и стоимость.
   - Independent verifier проверяет существование каждого ребра, суммарную стоимость и оптимальность в рамках выбранного bounded алгоритма.

5. **Planner и агенты**
   - Добавить typed recipes в существующий Agent Planner; не создавать второй planner/runtime.
   - Выбор агентов — детерминированный по capabilities, contracts и autonomy.
   - Если подходящего агента нет, предложить создать кандидата; не создавать, не одобрять и не активировать его без отдельного явного разрешения.
   - Plan hash продолжает фиксировать immutable agent pins. Approval обязателен до исполнения.

6. **Русский поток работы**
   - Реальные события: задача разобрана, DAG построен, агенты назначены, операция началась/завершилась, ветвь проверена, гипотеза отвергнута/подтверждена, verifier вынес verdict.
   - Гипотезы и ветви должны быть явными typed objects с ID, условиями, статусом и provenance; не имитировать скрытый chain-of-thought.
   - Отображать прогресс по фактическим событиям, не генерировать фиктивные проценты и завершения.

### Ограничения

- Никаких готовых LLM в runtime, чужих pretrained weights, distillation, imitation learning, Gradient Descent или обучения на корпусах.
- Не создавать новый orchestration/runtime поверх AgentCoordinator.
- Не обходить explicit approval, immutable agent pins, verifier gate или STOP.
- Не выдавать частичный, непроверенный или inconclusive результат за подтверждённый.
- Все search/logic recipes должны иметь bounded input sizes, шаги и время.
- Русский — основной язык пользовательского интерфейса и TUI.
- Computer Control остаётся P2 и не должен отодвигать reasoning и агентную архитектуру.

### Acceptance

- Planner строит typed proposal для каждого из четырёх task types.
- До approval не выполняется ни одна agent operation.
- После approval workflow запускается с immutable agent pins.
- Для каждого recipe существует независимая проверка, не повторяющая слепо тот же executor path.
- Только verifier verdict passed открывает downstream и позволяет workflow завершиться succeeded.
- failed/inconclusive/malformed evidence блокируют дальнейшие шаги.
- Русский live stream показывает реальные стадии, agent handoffs, результаты и verification verdicts.
- Гипотезы/ветви имеют durable IDs, статусы и provenance.
- STOP до запуска, между шагами и во время verifier продолжает работать.
- Тесты покрывают exactness, domain restrictions, false positives, counterexamples, bounded limits, verifier disagreement, approval, replay, STOP и callback failures.
- Полный CI Python 3.11–3.14, bootstrap, doctor, platform detection и TUI smoke зелёные.

После этой задачи — расширять собственные математические/логические механизмы и агентные специализации. Computer Control остаётся P2.


### Текущий статус реализации

В PR #35 реализован первый ограниченный вертикальный срез:
- typed compiler для equation, propositional logic, Horn deduction и graph path;
- Planner строит executor → verifier DAG и блокирует proposal при отсутствии полной пары;
- четыре verifier capabilities добавлены в закрытый ReasoningEngine registry;
- executor и verifier должны иметь разные immutable identities/spec hashes и непересекающиеся capability sets;
- verifier получает исходный typed input, artifact и output SHA-256; Coordinator фиксирует отдельный workflow VerificationRecord и требует verdict passed;
- явный approval, immutable pins и STOP остаются обязательными;
- тесты покрывают четыре end-to-end workflow и отрицательный forged-artifact case.

Это **не закрывает весь P0**. Оставшиеся требования:
1. Equation: domain restrictions, declared variables, extraneous-root checks for richer equations.
2. Propositional logic: explicit requested task semantics (satisfiable/tautology/entailment), variable lists and counterexample artifacts.
3. Horn: explicit goal queries and proof-chain/closure artifacts.
4. Graph: richer constraints and bounded/inconclusive result semantics.
5. Durable typed hypotheses/branches with IDs, status and provenance; real Russian progress events for each stage.
6. Bounded/time-budget tests, verifier disagreement/inconclusive tests, STOP at each handoff, and full CI across Python 3.11–3.14 plus bootstrap/doctor/platform/TUI smoke.

Не объявлять P0 закрытым, пока эти acceptance criteria не реализованы и не подтверждены зелёным CI.


### Current branch increment — algorithmic truth-table branches (not yet merged)

- `HypothesisManager.record_branch_evidence` stores bounded append-only JSON evidence with deterministic evidence IDs and provenance; duplicate evidence replay is idempotent.
- AgentCoordinator now materializes one child branch for each persisted truth-table assignment (maximum 256), stores the assignment and formula value, and links it to executor provenance.
- Child branch status remains `running` until independent verifier `passed`; then true rows become `supported`, false rows become `rejected` and are identified as counterexamples for tautology/entailment. Missing rows beyond the cap become one explicit `inconclusive` trace-limit branch.
- Tests were added for evidence replay/provenance and a full Planner→executor→verifier logic workflow. CI has not yet run for this branch; do not mark this increment verified until PR/push/post-merge checks pass.

### P0 progress — durable hypotheses and branches (PR #36, merged)

PR #36 is part of main at `e70056ea04faa3e594fecc6defc19dccc8371927925e944fded12f0c4a4b62c0`.

- `HypothesisManager` and typed `HypothesisRecord` / `BranchRecord` read models use the existing SQLite-backed DurableEventBus.
- Creation and lifecycle transitions are append-only events with provenance; state is reconstructed from durable history.
- Same-task references and legal lifecycle transitions are checked.
- Russian TUI renders hypothesis and branch creation/status events.
- `TaskRuntime.get_trace` resolves provenance referenced by task events.
- PR #36 push CI #53171299724 passed Python 3.11–3.14 with 465 unit tests per interpreter plus setup/doctor/platform/TUI smoke.

### Current P0 implementation — coordinator/verifier integration

Merged to main in PR #37; merge commit / current main HEAD: `1d50beae2cd0981350a8b5646356f09887951f775da8c9aa0524bbb09eef44ce`.

Implemented and merged in PR #37; PR/push CI passed on January 1, 2027, and post-merge main CI #53189129843 also succeeded:
- `HypothesisManager.propose`, `transition_hypothesis` and `transition_branch` accept validated parent provenance IDs, so hypothesis creation can point to the actual agent execution and operation records, and final transitions can point to verifier provenance.
- For an executor step with `requires_verification=true`, Coordinator creates a deterministic hypothesis and verification branch only after a real successful execution result exists.
- The hypothesis moves to `testing`; the branch moves to `running`. They become `supported`, `rejected` or `inconclusive` only from the independent verifier verdict.
- If the workflow fails or STOP/cancellation occurs before a verifier verdict, reconciliation records `inconclusive`; it does not leave a branch falsely marked as running.
- Workflow-to-hypothesis linkage is a durable coordinator event and is rendered in the Russian stream.
- Replay/recovery reconciles the durable workflow and hypothesis histories without creating a second runtime or database.

**Still open after this integration:**
1. Propositional logic now creates durable child branches for every persisted truth-table assignment (up to 256), records assignment/value evidence and marks branches supported/rejected only after independent verification; false rows are explicit counterexamples.
2. Preserve an explicit inconclusive trace-limit branch when a truth table has more than 256 assignments.
3. Add actual candidate/pruning traces for bounded graph search and Horn rule matching, then persist their branch evidence and verifier-linked outcomes. Do not fabricate branches for the linear equation solver unless it later introduces genuine alternatives.
4. Expand STOP-at-each-handoff, verifier disagreement, malformed evidence, bounded/time-budget and replay tests.
5. CI for PR #37 passed on Python 3.11–3.14: 465 unit tests per interpreter, setup, doctor/diagnostics, platform detection and TUI smoke all passed. Runs: push #53175551176; PR #53175554927. Post-merge main workflow #53189129843 completed successfully.

Do not declare P0 complete until the remaining acceptance criteria above are implemented and verified.
