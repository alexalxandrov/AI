# Следующая задача ORIGIN

## P0 — Deterministic Reasoning Recipes & Independent Verifier Coverage v0

### Зачем

Базовое reasoning-ядро, multi-agent coordinator, отдельный verifier gate, Agent Planner и независимый STOP уже интегрированы. Следующий шаг — превратить существующие математические и логические механизмы в полноценные typed recipes, которые Planner может предложить, Coordinator — выполнить командой специализированных агентов, а независимый verifier — проверить отдельным методом.

Главный пользовательский результат: ORIGIN должен не просто выдавать ответ, а показывать на русском языке реальный поток решения — какие подзадачи созданы, какие агенты выбраны, какие ветви/гипотезы проверяются, что подтверждено, что отвергнуто и почему.

### Исходная база

- Main HEAD: 2643fa16f85200f8835cc6a1f7dde519f9d07cb2ae3469bf079c4380186a33f6.
- PR #23–#32 включены в main.
- PR #32 Independent STOP: PR CI 53161362632, push CI 53161357760, post-merge CI 53161505987 — success Python 3.11–3.14.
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


### P0 progress — durable hypotheses and branches (PR #36)

Implemented on branch `agent/gpt6/durable-hypothesis-branch-stream-v1`; PR #36 is open and is not part of main yet.

- Added `HypothesisManager` and typed `HypothesisRecord` / `BranchRecord` read models.
- Creation and lifecycle transitions are append-only events in the existing SQLite-backed DurableEventBus.
- Each event has provenance; transitions link to prior provenance.
- State is reconstructed from durable event history; same-task hypothesis/branch references and legal transitions are checked.
- Russian TUI renders hypothesis and branch creation/status events.
- `TaskRuntime.get_trace` now resolves provenance referenced by task events.
- Push workflow #53171299724 passed on Python 3.11–3.14: 465 unit tests per interpreter, bootstrap setup, doctor, platform detection and TUI smoke.

**Not yet complete:** recipe compiler, AgentPlanner and AgentCoordinator do not automatically create/update hypotheses or branches. This must be added only at real algorithmic decision points, with evidence and operation provenance. Do not synthesize hypotheses or branches.

Next P0 work:
1. Connect typed hypothesis/branch lifecycle to actual recipe execution and agent handoffs without adding a second runtime.
2. Add real branch points to bounded algorithms where alternatives are actually enumerated; record pruning reasons and counterexamples.
3. Add branch-level verifier outcomes and ensure only independently verified branches can support a final hypothesis.
4. Continue remaining equation domain, Horn goal, graph bound/inconclusive and STOP-boundary coverage.
