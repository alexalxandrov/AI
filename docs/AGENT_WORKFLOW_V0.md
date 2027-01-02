# Agent Workflow v0

## Назначение

`AgentCoordinator` связывает несколько активных специализированных агентов в один проверяемый сценарий. Workflow — декларативный JSON; он не содержит исполняемого кода. Каждый шаг выполняется через существующий `AgentRuntime` и `ReasoningEngine`.

## Запуск

```bash
python main.py agents coordinate workflow.json
```

Поток выполнения выводится в русском TUI. Итоговый JSON содержит статусы шагов, task/execution IDs, выходы, хэши и состояние проверки.

## Формат

Корневой объект содержит ровно три поля:

- `workflow_id` — уникальный идентификатор запуска (1–64 символа); ключ идемпотентности.
- `title` — краткое название сценария.
- `steps` — 1–16 шагов.

Каждый шаг содержит:

- `step_id` — уникальный идентификатор внутри workflow.
- `agent_id` — ID уже активированного агента.
- `inputs` — объект входных данных, соответствующий input contract агента.
- `operations` — типизированные операции, разрешённые спецификацией агента.
- `output_bindings` — декларативное сопоставление результата операций с output contract агента.
- `depends_on` — необязательный список непосредственных зависимостей.
- `role` — `executor` (по умолчанию) или `verifier`.
- `requires_verification` — для executor шага включает обязательный независимый verifier gate (по умолчанию false).
- `verifies` — для verifier шага указывает ID executor шага, который проверяется.

Если executor задаёт `requires_verification: true`, план обязан содержать ровно один verifier step с `verifies` на этот executor. Верификатор обязан зависеть от целевого шага, иметь другой agent identity и непересекающийся набор capabilities. Любой downstream шаг, использующий обязательный target, обязан зависеть и от verifier step. Один только output contract check AgentRuntime не считается независимой проверкой.

### Передача результата

В `inputs` последующего шага можно использовать точную ссылку:

```json
{
  "$workflow_ref": "solve",
  "path": ["numerator"]
}
```

Ссылка допустима только на шаг, явно указанный в `depends_on`. `path` проходит по ключам объектов и индексам массивов. Ссылки разрешаются только после успешного завершения зависимости. Отсутствующий путь, неизвестная зависимость или цикл блокируют workflow.

Для метаданных завершённого шага доступен зарезервированный путь `["$meta", "output_sha256"]` (также доступны `agent_id`, `agent_version`, `candidate_id`, `spec_sha256`, `execution_id`, `task_id` и `capability_ids`). Например, verifier передаёт в собственную capability точный hash проверяемого результата.

### Независимая проверка

Verifier output обязан содержать:
- `verdict`: `passed`, `failed` или `inconclusive`;
- `checked_output_sha256`: hash target output, совпадающий с durable metadata;
- `evidence`: непустое объяснение/доказательство;
- `method_id`: идентификатор независимого метода.

Координатор сохраняет отдельную `VerificationRecord` с `independent=true`, verifier identity/version, checked artifact hash, verdict, evidence и provenance. `verification_independent=true` появляется у target только после `passed`. `failed`, `inconclusive`, неверный hash или отсутствие evidence блокируют workflow и downstream шаги.

Первая независимая capability: `math.verify_rational` — отдельный `fractions.Fraction` oracle для сверки заявленного numerator/denominator с выражением.

## Порядок и ограничения

- Выполнение строго последовательное и детерминированное; параллельное исполнение не входит в v0.
- Порядок массива не обязан совпадать с порядком выполнения: применяется топологическая сортировка.
- План ограничен 64 KiB, глубина JSON — 32, число узлов — 16 384.
- Один передаваемый output ограничен 256 KiB.
- Workflow заранее фиксирует активные версии, candidate IDs и SHA-256 всех используемых агентов. Если версия меняется до исполнения шага, workflow завершается ошибкой.
- Ошибка шага останавливает downstream; частичный успех не выдаётся за общий успех.
- Исполнитель задаётся явно в JSON. Автоматического выбора агентов по произвольному естественному языку пока нет.
- Workflow не даёт агентам новых capabilities и не исполняет произвольный Python, shell или код из файлов.

## Идемпотентность и восстановление

`workflow_id` привязывается к SHA-256 плана. Повтор завершённого сценария возвращает сохранённый результат без повторного выполнения. Повтор с тем же ID и другим содержимым отклоняется. Для нового запуска/повтора после терминальной ошибки нужен новый `workflow_id`.

События старта, назначения, завершения шагов, ошибки и итоговый статус сохраняются в общем SQLite/DurableEventBus. Завершённые шаги могут быть восстановлены из журнала после прерывания. Provenance каждого успешного handoff ссылается на provenance исходного agent execution.

## Проверка результата

`AgentRuntime` проверяет output по контракту агента. Эта проверка является проверкой формы/типа данных и **не считается независимой проверкой правильности результата**. Поле `verification_independent` в workflow result отражает это различие. Независимая проверка должна быть реализована отдельным специализированным verifier-агентом или независимым механизмом в отдельном шаге workflow.

## Пример структуры

```json
{
  "workflow_id": "math-review-001",
  "title": "Вычислить и независимо проверить результат",
  "steps": [
    {
      "step_id": "verify",
      "agent_id": "math-verifier",
      "role": "verifier",
      "verifies": "solve",
      "depends_on": ["solve"],
      "inputs": {
        "expression": "2+2",
        "numerator": {"$workflow_ref": "solve", "path": ["numerator"]},
        "denominator": {"$workflow_ref": "solve", "path": ["denominator"]},
        "output_sha256": {"$workflow_ref": "solve", "path": ["$meta", "output_sha256"]}
      },
      "operations": [
        {
          "node_id": "verify_rational",
          "capability": "math.verify_rational",
          "arguments": {
            "expression": {"$input": "expression"},
            "numerator": {"$input": "numerator"},
            "denominator": {"$input": "denominator"},
            "output_sha256": {"$input": "output_sha256"}
          }
        }
      ],
      "output_bindings": {
        "verdict": {"$ref": "verify_rational", "path": ["verdict"]},
        "checked_output_sha256": {"$ref": "verify_rational", "path": ["checked_output_sha256"]},
        "evidence": {"$ref": "verify_rational", "path": ["evidence"]},
        "method_id": {"$ref": "verify_rational", "path": ["method_id"]}
      }
    },
    {
      "step_id": "solve",
      "agent_id": "math-specialist",
      "requires_verification": true,
      "inputs": {"expression": "2+2"},
      "operations": [
        {
          "node_id": "calculate",
          "capability": "math.evaluate",
          "arguments": {"expression": {"$input": "expression"}}
        }
      ],
      "output_bindings": {
        "numerator": {"$ref": "calculate", "path": ["numerator"]},
        "denominator": {"$ref": "calculate", "path": ["denominator"]}
      }
    }
  ]
}
```

Пример иллюстрирует только форму DAG. Конкретные `agent_id`, входные/выходные контракты и capabilities должны существовать в активных спецификациях агентов. Сценарий не будет работать, пока эти агенты не созданы, протестированы, одобрены и активированы.

## Operation budgets

Workflow ограничен 16 steps и 64 reasoning operations суммарно по всем steps. Coordinator проверяет общий лимит при нормализации до durable workflow start; каждый step дополнительно проверяется по max_operations активного pinned Agent Spec.
