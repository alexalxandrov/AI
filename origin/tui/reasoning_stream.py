"""Compact Russian renderer for persisted ORIGIN events and reasoning DAGs.

This module renders only supplied records. It does not infer or fabricate internal
reasoning, progress, operation states, or verification results.
"""
from __future__ import annotations

import errno
import shutil
from collections.abc import Mapping
import sys
from datetime import timezone
from typing import Any, Iterable, TextIO


_EVENT_LABELS = {
    "task.received": "ЗАДАЧА",
    "task.graph_created": "ГРАФ",
    "task.workflow_event_linked": "СОБЫТИЕ АГЕНТА",
    "task.status_changed": "СТАТУС",
    "reasoning.operation_started": "ЗАПУСК",
    "reasoning.operation_failed": "ОШИБКА",
    "reasoning.operation_blocked": "БЛОКИРОВКА",
    "math.expression_evaluated": "РЕЗУЛЬТАТ",
    "math.linear_equation_solved": "РЕЗУЛЬТАТ",
    "logic.formula_classified": "РЕЗУЛЬТАТ",
    "reasoning.horn_closure_computed": "РЕЗУЛЬТАТ",
    "math.graph_path_searched": "РЕЗУЛЬТАТ",
    "agent.execution_started": "АГЕНТ",
    "agent.execution_completed": "АГЕНТ ГОТОВ",
    "agent.execution_failed": "АГЕНТ ОШИБКА",
    "agent.output_contract_failed": "КОНТРАКТ",
    "agent.workflow_started": "СЦЕНАРИЙ",
    "agent.workflow_step_started": "НАЗНАЧЕНИЕ",
    "agent.workflow_step_completed": "ПОДЗАДАЧА ГОТОВА",
    "agent.workflow_step_failed": "ПОДЗАДАЧА ОШИБКА",
    "agent.workflow_step_cancelled": "ПОДЗАДАЧА ОТМЕНЕНА",
    "agent.workflow_completed": "СЦЕНАРИЙ ГОТОВ",
    "agent.workflow_failed": "СЦЕНАРИЙ ОШИБКА",
    "agent.workflow_stop_requested": "STOP ЗАПРОШЕН",
    "agent.workflow_cancelled": "СЦЕНАРИЙ ОТМЕНЁН",
    "agent.execution_cancelled": "АГЕНТ ОСТАНОВЛЕН",
    "reasoning.operation_cancelled": "ОПЕРАЦИЯ ОТМЕНЕНА",
    "reasoning.hypothesis_created": "ГИПОТЕЗА СОЗДАНА",
    "reasoning.hypothesis_status_changed": "СТАТУС ГИПОТЕЗЫ",
    "reasoning.branch_created": "ВЕТВЬ ОТКРЫТА",
    "reasoning.branch_status_changed": "СТАТУС ВЕТВИ",
    "reasoning.branch_evidence_recorded": "ДОКАЗАТЕЛЬСТВО ВЕТВИ",
    "agent.workflow_verification_completed": "ПРОВЕРКА ПРОЙДЕНА",
    "agent.workflow_verification_failed": "ПРОВЕРКА НЕ ПРОЙДЕНА",
    "agent.workflow_verification_inconclusive": "ПРОВЕРКА НЕОПРЕДЕЛЁННА",
    "agent.workflow_hypothesis_linked": "ГИПОТЕЗА ПРИВЯЗАНА",
    "agent.plan_scan_started": "ПОДБОР АГЕНТОВ",
    "agent.plan_candidate_checked": "ПРОВЕРКА КАНДИДАТА",
    "agent.plan_agent_selected": "АГЕНТ ВЫБРАН",
    "agent.plan_dag_built": "WORKFLOW ПОСТРОЕН",
    "agent.plan_proposed": "ПЛАН ПРЕДЛОЖЕН",
    "agent.plan_blocked": "ПЛАН ЗАБЛОКИРОВАН",
    "agent.plan_approved": "ПЛАН ОДОБРЕН",
    "agent.plan_rejected": "ПЛАН ОТКЛОНЁН",
    "agent.plan_cancelled": "ПЛАН ОТМЕНЁН",
    "agent.plan_stop_requested": "STOP ЗАПРОШЕН",
    "agent.plan_execution_cancelled": "ПЛАН ОТМЕНЁН",
    "agent.plan_execution_started": "ПЛАН В РАБОТЕ",
    "agent.plan_completed": "ПЛАН ВЫПОЛНЕН",
    "agent.plan_failed": "ПЛАН ОШИБКА",
}


_STATUS_LABELS = {
    "queued": "ОЧЕРЕДЬ",
    "running": "ВЫПОЛНЯЕТСЯ",
    "succeeded": "УСПЕХ",
    "failed": "ОШИБКА",
    "blocked": "БЛОКИРОВКА",
    "cancelled": "ОТМЕНА",
    "planned": "ПЛАН",
    "skipped": "ПРОПУСК",
    "unverified": "НЕ ПРОВЕРЕНО",
    "passed": "ПРОВЕРЕНО",
    "not_run": "НЕ ЗАПУЩЕНА",
    "inconclusive": "НЕОПРЕДЕЛЁННО",
    "pruned": "ОТСЕЧЕНО",
    "needs_review": "ТРЕБУЕТ ПРОВЕРКИ",
    "proposed": "ПРЕДЛОЖЕНА",
    "testing": "ПРОВЕРЯЕТСЯ",
    "supported": "ПОДТВЕРЖДЕНА",
    "rejected": "ОТВЕРГНУТА",
    "superseded": "ЗАМЕНЕНА",
    "open": "ОТКРЫТА",
}

_TRACE_DECISION_LABELS = {
    "queued": "ДОБАВЛЕН В ОЧЕРЕДЬ",
    "pruned": "ОТСЕЧЕНО",
    "stale": "УСТАРЕВШАЯ ЗАПИСЬ ФРОНТИРА",
    "matched": "СОПОСТАВЛЕНИЕ УСПЕШНО",
    "no_match": "НЕТ СОПОСТАВЛЕНИЯ",
}

_TRACE_REASON_LABELS = {
    "no_finalized_route": "подтверждённого маршрута к узлу ещё нет",
    "candidate_better_than_finalized": "кандидат лучше текущего маршрута",
    "finalized_route_not_worse": "уже найден маршрут не хуже кандидата",
    "frontier_entry_superseded": "запись фронтира устарела после улучшения маршрута",
    "predicate_mismatch": "не совпадает предикат",
    "arity_mismatch": "не совпадает число аргументов",
    "constant_mismatch": "не совпадает константа",
    "variable_conflict": "конфликт уже заданной переменной",
    "matched": "посылка совпала с фактом",
}


def _clean(value: Any) -> str:
    """Remove control characters so event text cannot inject terminal commands."""
    text = str(value)
    return "".join(char if char.isprintable() else " " for char in text).strip()


def _short_hash(value: Any) -> str:
    if not isinstance(value, str) or not value:
        return "-"
    return value[:12]


def _truncate(value: str, width: int) -> str:
    if width < 8:
        width = 8
    if len(value) <= width:
        return value
    return value[: width - 1] + "…"


def _timestamp(value: Any) -> str:
    if hasattr(value, "astimezone"):
        try:
            return value.astimezone(timezone.utc).strftime("%H:%M:%S")
        except (ValueError, OverflowError):
            pass
    return _clean(value)[:24] or "время неизвестно"


def format_event(sequence: int, event: Any, *, width: int = 180) -> str:
    """Format one durable event using only its persisted fields."""
    payload = dict(getattr(event, "payload", {}) or {})
    event_type = _clean(getattr(event, "event_type", "event"))
    label = _EVENT_LABELS.get(event_type, "СОБЫТИЕ")
    short_type = event_type.rsplit(".", 1)[-1] if label != "СОБЫТИЕ" else event_type
    parts = [f"[{sequence:05d} {_timestamp(getattr(event, 'occurred_at', '?'))}]",
             f"[{label}]", short_type]
    node_id = payload.get("node_id")
    capability = payload.get("capability_id") or payload.get("capability")
    version = payload.get("version") or payload.get("capability_version")
    hypothesis_id = payload.get("hypothesis_id")
    branch_id = payload.get("branch_id")
    if not event_type.startswith("agent.workflow_verification_"):
        if hypothesis_id:
            parts.append(f"гипотеза={_clean(hypothesis_id)[:20]}")
        if branch_id:
            parts.append(f"ветвь={_clean(branch_id)[:20]}")
    proposal_id = payload.get("proposal_id")
    if proposal_id:
        parts.append(f"proposal={_clean(proposal_id)}")
    approved_by = payload.get("approved_by") or payload.get("rejected_by") or payload.get("cancelled_by")
    if approved_by:
        parts.append(f"актор={_clean(approved_by)}")
    statement = payload.get("statement")
    if statement:
        parts.append(f"тезис={_truncate(_clean(statement), 44)}")
    condition = payload.get("condition")
    if condition:
        parts.append(f"условие={_truncate(_clean(condition), 44)}")
    reason = payload.get("reason") or payload.get("error")
    if reason:
        parts.append(f"причина={_truncate(_clean(reason), 48)}")
    missing = payload.get("missing_capabilities")
    if missing:
        parts.append(f"нет_capabilities={_truncate(','.join(_clean(item) for item in missing), 48)}")
    selections = payload.get("selections")
    if selections:
        selected_ids = [
            f"{item.get('agent_id', '')}@{item.get('version', '?')}"
            for item in selections if isinstance(item, Mapping)
        ]
        if selected_ids:
            parts.append(f"агенты={_truncate(','.join(_clean(item) for item in selected_ids), 48)}")
    rationale = payload.get("rationale")
    if rationale:
        parts.append(f"почему={_truncate(_clean(rationale), 48)}")
    candidate_id = payload.get("candidate_id")
    if candidate_id:
        parts.append(f"candidate={_clean(candidate_id)[:16]}")
    capability_id = payload.get("capability_id")
    if capability_id:
        parts.append(f"capability={_clean(capability_id)}")
    candidate_status = payload.get("candidate_status")
    if candidate_status:
        parts.append(f"проверка={_clean(candidate_status)}")
    selection = payload.get("selection")
    if isinstance(selection, Mapping):
        selected_agent = selection.get("agent_id")
        selected_version = selection.get("version")
        if selected_agent:
            parts.append(f"выбор={_clean(selected_agent)}@{_clean(selected_version or '?')}")
    plan_hash = payload.get("plan_sha256")
    if plan_hash and event.event_type.startswith("agent.plan_"):
        parts.append(f"plan_sha256={_short_hash(plan_hash)}")
    source_event_type = payload.get("source_event_type")
    if source_event_type:
        parts.append(f"источник={_clean(source_event_type)}")
    workflow_id = payload.get("workflow_id")
    step_id = payload.get("step_id")
    if workflow_id:
        parts.append(f"сценарий={_clean(workflow_id)}")
    if step_id:
        parts.append(f"подзадача={_clean(step_id)}")
    target_step_id = payload.get("target_step_id")
    if target_step_id:
        parts.append(f"проверяется={_clean(target_step_id)}")
    verifier_agent_id = payload.get("verifier_agent_id")
    if verifier_agent_id:
        parts.append(f"верификатор={_clean(verifier_agent_id)}")
    verdict = payload.get("verdict")
    if verdict:
        parts.append(f"вердикт={_STATUS_LABELS.get(str(verdict), _clean(verdict))}")
    method_id = payload.get("method_id")
    if method_id:
        parts.append(f"метод={_clean(method_id)}")
    agent_id = payload.get("agent_id")
    agent_version = payload.get("agent_version")
    if agent_id:
        suffix = f"@{_clean(agent_version)}" if agent_version else ""
        parts.append(f"агент={_clean(agent_id)}{suffix}")
    if node_id:
        parts.append(f"узел={_clean(node_id)}")
    if capability:
        suffix = f"@{_clean(version)}" if version else ""
        parts.append(f"механизм={_clean(capability)}{suffix}")
    status = payload.get("operation_status")
    if status:
        parts.append(f"операция={_STATUS_LABELS.get(str(status), _clean(status))}")
    agent_status = payload.get("status")
    if agent_status:
        parts.append(f"статус={_STATUS_LABELS.get(str(agent_status), _clean(agent_status))}")
    verification_status = payload.get("verification_status")
    if verification_status:
        parts.append(f"проверка={_STATUS_LABELS.get(str(verification_status), _clean(verification_status))}")
    checked_hash = payload.get("checked_output_sha256")
    if checked_hash:
        parts.append(f"проверяемый_sha256={_short_hash(checked_hash)[:8]}")
    evidence = payload.get("evidence")
    if evidence:
        if isinstance(evidence, Mapping):
            evidence_label = evidence.get("kind", "evidence")
            evidence_decision = evidence.get("decision")
            parts.append(f"evidence={_clean(evidence_label)}")
            if evidence_decision:
                parts.append(
                    f"решение_ветви={_TRACE_DECISION_LABELS.get(str(evidence_decision), _STATUS_LABELS.get(str(evidence_decision), _clean(evidence_decision)))}"
                )
            evidence_reason = evidence.get("reason")
            if evidence_reason:
                reason_label = _TRACE_REASON_LABELS.get(str(evidence_reason), _clean(evidence_reason))
                parts.append(f"причина={_truncate(reason_label, 64)}")
        else:
            parts.append(f"evidence={_truncate(_clean(evidence), 48)}")
    evidence_id = payload.get("evidence_id")
    if evidence_id:
        parts.append(f"evidence_id={_clean(evidence_id)[:20]}")
    input_hash = payload.get("input_sha256")
    result_hash = payload.get("result_sha256") or payload.get("output_sha256")
    if input_hash:
        parts.append(f"вход={_short_hash(input_hash)[:8]}")
    if result_hash:
        parts.append(f"выход={_short_hash(result_hash)[:8]}")
    message = _clean(getattr(event, "message", "") or "")
    line = " ".join(parts)
    if message:
        line += " — " + message
    return _truncate(line, width)


class StreamRenderer:
    """Synchronous event sink with bounded line width and broken-pipe tolerance."""

    def __init__(self, stream: TextIO | None = None, *, width: int | None = None) -> None:
        self.stream = stream if stream is not None else sys.stdout
        if width is None:
            width = 180
        self.width = max(60, min(int(width), 180))
        self.closed = False

    def render(self, item: Any) -> None:
        if self.closed:
            return
        line = format_event(item.sequence, item.event, width=self.width)
        try:
            self.stream.write(line + "\n")
            self.stream.flush()
        except BrokenPipeError:
            self.closed = True
        except OSError as exc:
            if exc.errno == errno.EPIPE:
                self.closed = True
            else:
                raise


def _status(value: Any) -> str:
    raw = getattr(value, "value", value)
    return _STATUS_LABELS.get(str(raw), _clean(raw))


def render_graph(
    graph: Any,
    operations: Iterable[Any] = (),
    verifications: Iterable[Any] = (),
    *,
    width: int = 180,
) -> list[str]:
    """Render DAG nodes in deterministic topological order with real audit states."""
    operation_by_node = {
        item.node_id: item for item in operations if getattr(item, "node_id", None)
    }
    verification_by_id = {item.verification_id: item for item in verifications}
    lines = [f"ГРАФ {graph.graph_id} | узлов: {len(graph.nodes)}"]
    by_id = {node.node_id: node for node in graph.nodes}
    for node_id in graph.topological_order():
        node = by_id[node_id]
        operation = operation_by_node.get(node_id)
        operation_status = operation.status if operation is not None else node.status
        capability = node.metadata.get("capability_id", node.node_type)
        version = node.metadata.get("capability_version")
        capability_text = f"{_clean(capability)}" + (f" v{_clean(version)}" if version else "")
        dependencies = ", ".join(node.dependencies) if node.dependencies else "нет"
        verification = None
        if operation is not None:
            for verification_id in operation.verification_ids:
                verification = verification_by_id.get(verification_id)
                if verification is not None:
                    break
        verification_text = _status(verification.status) if verification is not None else "НЕТ ЗАПИСИ"
        line = (
            f"  [{_status(operation_status)}] {node.node_id} | {capability_text} "
            f"| зависит: {dependencies} | проверка: {verification_text}"
        )
        if operation is not None:
            input_hash = _short_hash(operation.input_hashes[0]) if operation.input_hashes else "-"
            result_hash = _short_hash(operation.result_hash)
            line += f" | вход={input_hash} | результат={result_hash}"
        lines.append(_truncate(line, width))
    return lines


def render_trace(
    trace: Any,
    operations: Iterable[Any] = (),
    verifications: Iterable[Any] = (),
    provenance: Iterable[Any] = (),
    *,
    include_provenance: bool = False,
    width: int = 120,
) -> str:
    """Render a durable task trace, DAG and audit records without hidden reasoning."""
    operations = tuple(operations)
    verifications = tuple(verifications)
    provenance = tuple(provenance)
    lines = [
        f"ЗАДАЧА {trace.task.task_id} | {_status(trace.task.status)} | тип={_clean(trace.task.task_type)}",
        f"СОБЫТИЯ: {len(trace.events)} | ГРАФОВ: {len(trace.graphs)} | ОПЕРАЦИЙ: {len(operations)}",
    ]
    if trace.events:
        lines.append("ЖУРНАЛ СОБЫТИЙ")
        for stored in trace.events:
            lines.append(format_event(stored.sequence, stored.event, width=width))
    for graph in trace.graphs:
        lines.extend(render_graph(graph, operations, verifications, width=width))
    if include_provenance:
        provenance_by_id = {item.provenance_id: item for item in provenance}
        if operations:
            lines.append("PROVENANCE")
        for operation in operations:
            for provenance_id in operation.provenance_ids:
                record = provenance_by_id.get(provenance_id)
                if record is None:
                    lines.append(f"  {operation.node_id}: provenance {provenance_id} не найден")
                    continue
                parents = ", ".join(record.parent_ids) if record.parent_ids else "нет"
                lines.append(
                    f"  {operation.node_id}: {record.provenance_id} | источник={_clean(record.source)} "
                    f"| метод={_clean(record.method or '-')} | родители={parents}"
                )
    return "\n".join(lines)
