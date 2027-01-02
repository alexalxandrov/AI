# Agent Runtime v0

## Назначение

Agent Runtime запускает активную декларативную спецификацию агента через существующий `ReasoningEngine`. Фабрика отвечает за создание, статическую проверку и активацию; Runtime — за один конкретный invocation, output binding, проверку выхода и durable execution record.

Runtime не запускает отдельный agent process, не исполняет код спецификации/Skill, не содержит собственного solver и не использует модель или внешние API.

## Invocation

Публичный API:

```python
AgentRuntime(root, store).execute(
    agent_id,
    inputs,
    operations,
    output_bindings,
    on_event=None,
)
```

- `inputs` — JSON object, проходит input contract и max_input_bytes в AgentFactory.
- `operations` — типизированные операции ReasoningEngine. Capability IDs должны присутствовать в активной спецификации; версия сверяется с текущим CapabilityRegistry; число операций ограничено max_operations. Это ограничение проверяет AgentFactory при подготовке и независимо повторно проверяет AgentRuntime по неизменяемой активной спецификации до записи execution-start и передачи запроса в ReasoningEngine. Нарушение или некорректный бюджет блокируют dispatch.
- `$input` references в аргументах разрешаются фабрикой только из входного объекта.
- `output_bindings` — декларативная карта выходных полей. Каждое поле должно существовать в output contract; все required-поля обязаны иметь binding.
- Binding имеет точную форму `{"$ref":"node_id","path":["field",0]}`. Ссылка обязана указывать на узел текущего плана; path проходит только через существующие object keys/array indexes, без eval или вычисляемых выражений.
- Перед исполнением Runtime детерминированно переименовывает node IDs с namespace, зависящим от execution ID; одновременно переназначаются `depends_on` и внутренние `$ref` references. Это предотвращает глобальные SQLite node_id collisions между разными invocation, сохраняя исходные ID для output_bindings. Таблица исходных/сохранённых node IDs включается в финальный durable event и provenance. Request ID также scoped к execution ID. После подготовки и rewrite запрос снова проходит `validate_request`, а исполняется только `ReasoningEngine`.

## Output contract

После успешного ReasoningEngine выполнения Runtime:
1. извлекает declared output fields через output_bindings;
2. проверяет результат по активному output contract;
3. проверяет max_output_bytes;
4. формирует VerificationRecord (PASSED или FAILED) с указанием метода и evidence;
5. связывает результат ProvenanceRecord с активным candidate provenance и provenance операций;
6. атомарно сохраняет verification, provenance и durable EventRecord.

Reasoning Engine operation verifications и Agent output-contract verification имеют разные значения: последняя структурная проверка контракта не объявляется независимым математическим verifier.

При ошибке ReasoningEngine execution Runtime сохраняет execution_failed event и VerificationRecord NOT_RUN; он не выдаёт частичный output за успешный результат. Если вычисление прошло, но output binding/contract не прошёл, задача ReasoningEngine остаётся с собственным фактическим статусом, а Agent execution отмечается FAILED с VerificationRecord FAILED.

## Идемпотентность и восстановление

Execution ID детерминирован из active spec hash, normalized inputs/operations, output_bindings и invocation title. Raw input SHA-256 хранится отдельно от canonical request SHA-256. Завершённый execution восстанавливается из event journal и не запускается повторно. Если ReasoningEngine task уже успешно завершился, но запись Agent Runtime outcome сорвалась, повторный вызов использует idempotent replay ReasoningEngine и дописывает Agent Runtime verification/provenance/event; результат отмечается duplicate.

Результат сохраняется одной SQLite transaction: VerificationRecord + ProvenanceRecord + EventRecord. При ошибке записи эти записи откатываются вместе. Сам reasoning task и его события имеют собственную транзакционную историю и сохраняются независимо.

Active agent version проверяется до подготовки плана, после подготовки и после вычисления. Если active pointer сменился во время invocation, результат не принимается в качестве выхода нового активного агента.

## CLI

Входные примеры:
- `examples/agent-inputs.json`
- `examples/agent-operations.json`
- `examples/agent-output-bindings.json`

Исполнение активного агента:

    python main.py agents execute arithmetic-helper \
        examples/agent-inputs.json \
        examples/agent-operations.json \
        examples/agent-output-bindings.json

CLI выводит реальные ReasoningEngine events, затем итоговый AgentExecutionResult: execution_id, agent/version, task_id, status, output, verification status, event ID/sequence и duplicate marker.

## Границы v0

- Нет запуска агентов как отдельных процессов или фоновых workers.
- Нет собственного планировщика, параллельного исполнения или multi-agent delegation.
- Нет execution of Python/Markdown/user-supplied code.
- No shell/subprocess, filesystem/desktop permissions or Computer Control.
- Нет LLM/pretrained weights/hidden model API/Gradient Descent/corpus training.
- Runtime uses one process per project DB in v0; no cross-process locking/leases. Concurrent independent writers are outside the supported boundary.


## Идемпотентность и последовательное исполнение

- В одном экземпляре AgentRuntime invocation сериализуются локальной блокировкой. Параллельное выполнение reasoning DAG не включается.
- Execution ID включает active spec hash, normalized inputs, typed operations, output bindings и title.
- Одинаковый завершённый invocation возвращает сохранённый AgentExecutionResult; новый calculation не запускается.
- Если ReasoningEngine уже завершил детерминированную задачу, но финальная Agent Runtime транзакция не записалась, повторное обращение использует replay существующей ReasoningEngine task и завершает agent-level audit.
- Вызовы одного AgentRuntime instance сериализуются локальной RLock; cross-process lease/lock не реализован, v0 предполагает один writer process на проектную SQLite DB.
- Прерванная задача, оставшаяся в TaskStatus.RUNNING после аварийного завершения процесса, не возобновляется автоматически. Её durable trace остаётся доступным; runtime не выдаёт её за успех и не запускает её повторно под тем же task identity.
