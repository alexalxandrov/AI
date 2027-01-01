#!/usr/bin/env python3
"""ORIGIN — единая точка входа. Bootstrap использует только стандартную библиотеку."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import signal
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from origin.core.reasoning import ReasoningEngine, ReasoningError, CapabilityRegistry
from origin.core.storage import SQLiteStore
from origin.core.task_runtime import TaskRuntime
from origin.tui.reasoning_stream import StreamRenderer, render_graph, render_trace
from origin.agents.coordinator import AgentCoordinator, AgentWorkflowStatus
from origin.agents.planner import AgentPlanner, AgentPlanStatus
from origin.agents.factory import (
    AgentFactory, AgentFactoryError, CandidateStatus, load_agent_spec,
    run_regression_suite,
)
from origin.agents.runtime import AgentExecutionStatus, AgentRuntime
from origin.skills.manager import SkillManager, parse_skill_markdown as parse_skill_document, REQUIRED_SKILL_SECTIONS
from origin.desktop import create_desktop_adapter
from origin.desktop.detection import detect_host_environment as _detect_host_environment, read_os_release as _read_os_release
from origin.desktop.models import CapabilityStatus

ROOT = Path(__file__).resolve().parent
CONFIG_DEFAULTS: dict[str, Any] = {
    "schema_version": 3,
    "language": "ru",
    "ui": {"theme": "mono_white_on_black", "mode": "tui"},
    "reasoning": {"enabled": True, "note": "Последовательный проверяемый reasoning v0."},
    "computer_control": {
        "enabled": False,
        "mode": "observe",
        "target_platforms": ["linux_x11", "linux_wayland", "macos"],
        "primary_linux_distribution": "kali",
        "linux_session_detection": "automatic",
        "adapter_status": {
            "linux_x11": "read_only_v0",
            "linux_wayland": "read_only_v0",
            "macos": "read_only_v0"
        },
        "require_confirmation_for": [
            "sending_messages", "submitting_forms", "purchases", "financial_transactions",
            "deleting_or_overwriting_data", "installing_software", "changing_security_settings",
            "privilege_escalation", "external_network_actions"
        ]
    }
}
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
SKILL_REQUIRED_FIELDS = ("id", "name", "version", "description")
SKILL_OPTIONAL_FIELDS = ("language", "compatibility", "requested_capabilities")
SKILL_ALLOWED_FIELDS = set(SKILL_REQUIRED_FIELDS + SKILL_OPTIONAL_FIELDS)
SKILL_CAPABILITY_RE = re.compile(r"^[a-z][a-z0-9._-]{0,127}$")
MAX_SKILL_BYTES = 1_000_000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def paths(root: Path) -> dict[str, Path]:
    return {
        "config": root / "config" / "origin.json",
        "registry": root / "skills" / "registry.json",
        "events": root / "logs" / "events.jsonl",
    }


def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    return _read_os_release(path)


def detect_host_environment(
    environ: dict[str, str] | None = None,
    os_release_path: Path = Path("/etc/os-release"),
    system: str | None = None,
) -> dict[str, str | bool]:
    return _detect_host_environment(environ, os_release_path, system)


def format_host_environment(info: dict[str, str | bool]) -> str:
    host = str(info.get("host", "unknown"))
    platform_name = (
        f"Linux / {info.get('distribution_name', 'unknown')}"
        if host == "linux" else host
    )
    return (
        f"{platform_name}; DE={info.get('desktop_environment', 'unknown')}; "
        f"сессия={info.get('session_type', 'headless_or_unknown')}; "
        f"GUI={'да' if info.get('graphical_session_detected') else 'нет'}"
    )


def _merge_defaults(existing: Any, defaults: Any) -> Any:
    """Добавляет новые настройки, не затирая пользовательские значения."""
    if isinstance(defaults, dict):
        current = existing if isinstance(existing, dict) else {}
        merged = dict(current)
        for key, value in defaults.items():
            if key not in merged:
                merged[key] = value
            else:
                merged[key] = _merge_defaults(merged[key], value)
        return merged
    return existing


def setup(root: Path = ROOT) -> list[str]:
    """Идемпотентная подготовка. Не использует sudo и не меняет настройки ОС."""
    required_dirs = (
        "config", "data", "logs", "agents", "experiments", "skills/inbox",
        "skills/active", "skills/rejected", "benchmarks"
    )
    created: list[str] = []
    for rel in required_dirs:
        target = root / rel
        existed = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        if not existed:
            created.append(rel)

    p = paths(root)
    if not p["config"].exists():
        p["config"].write_text(json.dumps(CONFIG_DEFAULTS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        created.append("config/origin.json")
    else:
        try:
            existing_config = json.loads(p["config"].read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise RuntimeError(f"Не удалось прочитать конфигурацию ORIGIN: {exc}") from exc
        if not isinstance(existing_config, dict):
            raise RuntimeError("Конфигурация ORIGIN должна быть JSON-объектом.")
        migrated_config = _merge_defaults(existing_config, CONFIG_DEFAULTS)
        try:
            migrated_config["schema_version"] = max(
                int(existing_config.get("schema_version", 1)),
                CONFIG_DEFAULTS["schema_version"],
            )
        except (TypeError, ValueError):
            migrated_config["schema_version"] = CONFIG_DEFAULTS["schema_version"]
        if migrated_config != existing_config:
            temporary_config = p["config"].with_suffix(".json.tmp")
            temporary_config.write_text(
                json.dumps(migrated_config, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary_config.replace(p["config"])
            created.append("config/origin.json (обновлена конфигурация)")
    if not p["registry"].exists():
        p["registry"].write_text("[]\n", encoding="utf-8")
        created.append("skills/registry.json")
    return created


def emit_event(event_type: str, message: str, root: Path = ROOT, **details: Any) -> dict[str, Any]:
    """Записывает фактическое событие, а не имитацию внутреннего монолога."""
    setup(root)
    event = {
        "event_id": str(uuid.uuid4()),
        "timestamp": now_iso(),
        "type": event_type,
        "message": message,
        "details": details,
    }
    with paths(root)["events"].open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return event


def load_registry(root: Path = ROOT) -> list[dict[str, Any]]:
    setup(root)
    try:
        data = json.loads(paths(root)["registry"].read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"Не удалось прочитать реестр скиллов: {exc}") from exc
    if not isinstance(data, list):
        raise RuntimeError("Реестр скиллов повреждён: ожидался список.")
    return data


def parse_skill_markdown(content: str) -> tuple[dict[str, str], str]:
    """Разбирает ограниченный front matter без YAML-парсера и исполнения."""
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("В начале Markdown-файла требуется блок метаданных между строками ---.")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration as exc:
        raise ValueError("Не найден конец блока метаданных (---).") from exc

    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"Некорректная строка метаданных: {line!r}")
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip().strip("\"'")
        if key not in SKILL_ALLOWED_FIELDS:
            raise ValueError(f"Недопустимое поле метаданных: {key}")
        if key in metadata:
            raise ValueError(f"Поле метаданных указано повторно: {key}")
        metadata[key] = value

    missing = [key for key in SKILL_REQUIRED_FIELDS if not metadata.get(key)]
    if missing:
        raise ValueError("Отсутствуют обязательные поля: " + ", ".join(missing))
    if "requested_capabilities" in metadata:
        try:
            capabilities = json.loads(metadata["requested_capabilities"])
        except json.JSONDecodeError as exc:
            raise ValueError("requested_capabilities должен быть JSON-массивом строк.") from exc
        if (
            not isinstance(capabilities, list)
            or len(capabilities) > 32
            or any(
                not isinstance(item, str) or not SKILL_CAPABILITY_RE.fullmatch(item.strip())
                for item in capabilities
            )
            or len({item.strip() for item in capabilities if isinstance(item, str)}) != len(capabilities)
        ):
            raise ValueError("requested_capabilities должен содержать до 32 уникальных непустых строк.")
        metadata["requested_capabilities"] = json.dumps(capabilities, ensure_ascii=False)
    for field in ("language", "compatibility"):
        if field in metadata and (not metadata[field] or len(metadata[field]) > 128):
            raise ValueError(f"{field} должен быть непустой строкой до 128 символов.")
    if not SKILL_ID_RE.fullmatch(metadata["id"]):
        raise ValueError("id должен содержать 2–64 символа: a-z, 0-9, точка, дефис или подчёркивание.")
    if not VERSION_RE.fullmatch(metadata["version"]):
        raise ValueError("version должна иметь вид X.Y.Z, допускается суффикс предварительного выпуска.")
    if len(metadata["name"]) > 100 or len(metadata["description"]) > 500:
        raise ValueError("Слишком длинное имя или описание скилла.")
    body = "\n".join(lines[end + 1:]).strip() + "\n"
    if not body.strip():
        raise ValueError("Тело Markdown-скилла не должно быть пустым.")
    return metadata, body


def import_skill(source: Path, root: Path = ROOT) -> dict[str, Any]:
    """Кладёт Markdown-скилл в очередь проверки; не активирует и не исполняет его."""
    setup(root)
    if source.suffix.lower() != ".md" or not source.is_file():
        raise ValueError("Источник должен быть существующим Markdown-файлом (.md).")
    raw = source.read_bytes()
    if len(raw) > MAX_SKILL_BYTES:
        raise ValueError(f"Размер скилла превышает лимит {MAX_SKILL_BYTES} байт.")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Markdown-скилл должен быть в кодировке UTF-8.") from exc
    metadata, _ = parse_skill_markdown(content)
    registry = load_registry(root)
    if any(
        item.get("id") == metadata["id"] and item.get("version") == metadata["version"]
        for item in registry
    ):
        raise ValueError(
            f"Skill {metadata['id']}@{metadata['version']} уже зарегистрирован; "
            "новая версия должна иметь другой version."
        )

    digest = hashlib.sha256(raw).hexdigest()
    stored_name = f"{metadata['id']}-{digest[:12]}.md"
    target = root / "skills" / "inbox" / stored_name
    target.write_bytes(raw)
    record = {
        **metadata,
        "sha256": digest,
        "source_filename": source.name,
        "stored_path": f"skills/inbox/{stored_name}",
        "status": "pending_review",
        "imported_at": now_iso(),
    }
    registry.append(record)
    paths(root)["registry"].write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    emit_event("skill.imported", "Markdown-скилл помещён на проверку.", root,
               skill_id=metadata["id"], sha256=digest, status="pending_review")
    return record


def list_skills(root: Path = ROOT) -> list[dict[str, Any]]:
    return load_registry(root)


def doctor(root: Path = ROOT) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    checks.append(("Python", sys.version_info >= (3, 11), f"{sys.version.split()[0]} (требуется 3.11+)"))
    try:
        config = json.loads(paths(root)["config"].read_text(encoding="utf-8"))
        checks.append(("Конфигурация", isinstance(config, dict) and config.get("schema_version") == 3,
                       "config/origin.json"))
    except (OSError, json.JSONDecodeError):
        checks.append(("Конфигурация", False, "не найдена или повреждена; запустите setup"))
    try:
        skills = load_registry(root)
        checks.append(("Реестр скиллов", True, f"{len(skills)} записей"))
    except RuntimeError as exc:
        checks.append(("Реестр скиллов", False, str(exc)))
    computer_control = config.get("computer_control", {}) if "config" in locals() and isinstance(config, dict) else {}
    configured_platforms = computer_control.get("target_platforms", []) if isinstance(computer_control, dict) else []
    expected_platforms = {"linux_x11", "linux_wayland", "macos"}
    checks.append((
        "Целевые платформы",
        isinstance(configured_platforms, list) and expected_platforms.issubset(set(configured_platforms)),
        "Linux X11, Linux Wayland, macOS (цели конфигурации; адаптеры ещё не реализованы)",
    ))
    try:
        checks.append(("Reasoning Engine", True, f"{len(CapabilityRegistry().list())} зарегистрированных возможностей; последовательное исполнение"))
    except Exception as exc:
        checks.append(("Reasoning Engine", False, str(exc)))
    runtime = detect_host_environment()
    checks.append(("Текущая среда", True, format_host_environment(runtime)))
    checks.append(("Основная Linux-цель", True, "Kali Linux; фактическая DE/session определяется автоматически"))
    checks.append(("Управление ПК", False, "выключено; OS adapters ещё не реализованы"))
    return checks


def _paint(enabled: bool) -> str:
    return "\033[40m\033[97m" if enabled else ""


def _reset(enabled: bool) -> str:
    return "\033[0m" if enabled else ""


def _clear(enabled: bool) -> None:
    if enabled:
        print("\033[2J\033[H", end="")


def show_recent_events(root: Path = ROOT, limit: int = 12) -> None:
    event_file = paths(root)["events"]
    if not event_file.exists():
        print("Пока нет зарегистрированных событий.")
        return
    for line in event_file.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            event = json.loads(line)
            print(f"[{event.get('timestamp', '?')}] {event.get('type', 'event')}: {event.get('message', '')}")
        except json.JSONDecodeError:
            print("[ошибка] Повреждённая строка журнала событий.")


def _task_trace_text(store: SQLiteStore, task_id: str, *, details: bool = False) -> str:
    runtime = TaskRuntime(store)
    trace = runtime.get_trace(task_id)
    operations = store.list_operations(task_id=task_id)
    verifications = store.list_verifications(task_id=task_id)
    provenance = []
    if details:
        pending = [identifier for operation in operations for identifier in operation.provenance_ids]
        seen: set[str] = set()
        while pending:
            identifier = pending.pop()
            if identifier in seen:
                continue
            seen.add(identifier)
            record = store.get_provenance(identifier)
            if record is not None:
                provenance.append(record)
                pending.extend(record.parent_ids)
    return render_trace(
        trace, operations, verifications, provenance,
        include_provenance=details,
    )


def _run_with_stop_signals(action):
    """Run an operation with Ctrl+C/SIGTERM mapped to a cooperative STOP token."""
    cancellation = CancellationToken()
    previous_handlers = {}

    def request_stop(signum, _frame):
        cancellation.request_stop(
            requested_by=f"signal:{signum}",
            reason="Пользователь запросил STOP через системный сигнал.",
        )

    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[stop_signal] = signal.getsignal(stop_signal)
        signal.signal(stop_signal, request_stop)
    try:
        return action(cancellation)
    finally:
        for stop_signal, previous_handler in previous_handlers.items():
            signal.signal(stop_signal, previous_handler)


def run_tui(root: Path = ROOT) -> int:
    setup(root)
    color = sys.stdout.isatty() and os.environ.get("TERM", "") != "dumb"
    _clear(color)
    print(_paint(color) + "ORIGIN | ЛОКАЛЬНАЯ СРЕДА РАССУЖДЕНИЙ")
    print("=" * 58)
    print("Интерфейс: TUI  |  Язык: русский  |  Тема: белый на чёрном")
    print("Состояние: reasoning v0 — последовательное исполнение с независимой проверкой")
    print("Трассировка: отображаются только реальные события программы")
    print("Команды: помощь, статус, trace, skills, stop <workflow_id>, выполнить <request.json>, возможности, clear, выход")
    print("-" * 58)

    while True:
        try:
            command = input("ORIGIN> ").strip()
        except (EOFError, KeyboardInterrupt):
            print(_reset(color) + "\nЗавершение ORIGIN.")
            return 0
        if not command:
            continue
        if command in {"exit", "quit", "выход"}:
            print(_reset(color) + "Завершение ORIGIN.")
            return 0
        if command in {"help", "помощь"}:
            print("помощь — справка; статус — состояние; trace — журнал событий; skills — реестр скиллов;")
            print("возможности — список механизмов; выполнить <request.json> — исполнить типизированный план;")
            print("stop <workflow_id> — независимый STOP для работающего multi-agent workflow;")
            print("clear — очистить экран; выход — завершить ORIGIN.")
        elif command in {"status", "статус"}:
            print("Режим: reasoning v0. Реестр возможностей активен; исполнение последовательное, результаты проверяются.")
            print("Целевые платформы: Kali Linux (X11/Wayland), macOS.")
            print("Среда: " + format_host_environment(detect_host_environment()))
            print(f"Путь проекта: {root}")
        elif command in {"trace", "трасса"}:
            show_recent_events(root)
        elif command.startswith("trace ") or command.startswith("трасса "):
            task_id = command.split(" ", 1)[1].strip()
            try:
                with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                    print(_task_trace_text(store, task_id))
            except (ReasoningError, RuntimeError, ValueError) as exc:
                print(f"Ошибка трассы: {exc}")
        elif command.startswith("stop "):
            workflow_id = command.split(" ", 1)[1].strip()
            try:
                with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                    result = StopController(store).request_stop(
                        workflow_id, requested_by="tui_user",
                        reason="STOP command from ORIGIN TUI.",
                    )
                print(
                    "STOP принят." if result.accepted
                    else f"STOP отклонён: workflow уже завершён ({result.terminal_event_type})."
                )
                print(json.dumps(result.to_dict(), ensure_ascii=False))
            except (ValueError, RuntimeError) as exc:
                print(f"Ошибка STOP: {exc}")
        elif command in {"skills", "скиллы"}:
            entries = list_skills(root)
            if not entries:
                print("Реестр пуст. Импорт: python main.py skills import путь/к/скиллу.md")
            for item in entries:
                print(f"{item['id']} | {item['name']} | {item['status']} | {item['sha256'][:12]}")
        elif command in {"возможности", "capabilities"}:
            for item in CapabilityRegistry().list():
                print(f"{item.capability_id} v{item.version} — {item.description_ru}; поля: {', '.join(item.required_arguments)}")
        elif command.startswith("выполнить "):
            request_path = Path(command.split(" ", 1)[1].strip()).expanduser()
            if not request_path.is_absolute():
                request_path = root / request_path
            try:
                request = json.loads(request_path.read_text(encoding="utf-8"))
                with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                    renderer = StreamRenderer()
                    result = _run_with_stop_signals(
                        lambda cancellation: ReasoningEngine(store).execute(
                            request, on_event=renderer.render, cancellation=cancellation,
                        )
                    )
                    for graph in store.list_task_graphs(result.task_id):
                        print("\n".join(render_graph(
                            graph, store.list_operations(task_id=result.task_id),
                            store.list_verifications(task_id=result.task_id),
                        )))
                print(f"Задача: {result.task_id} | статус: {result.status.value}")
                for node_id, output in result.outputs.items():
                    print(f"РЕЗУЛЬТАТ {node_id}: {json.dumps(output, ensure_ascii=False, indent=2)}")
            except (OSError, json.JSONDecodeError, ReasoningError, ValueError, RuntimeError) as exc:
                print(f"Ошибка reasoning: {exc}")
        elif command.startswith("ask ") or command.startswith("задача "):
            task = command.split(" ", 1)[1].strip()
            if not task:
                print("Задача пуста.")
                continue
            emit_event("task.received", "Получен текстовый запрос; для исполнения нужен типизированный план JSON.", root,
                       character_count=len(task), input_sha256=hashlib.sha256(task.encode("utf-8")).hexdigest())
            print("Текст принят. Автоматическое понимание естественного языка пока не заявляется; сформируйте request.json и используйте «выполнить».")
        elif command in {"clear", "очистить"}:
            _clear(color)
            print(_paint(color) + "ORIGIN | ЛОКАЛЬНАЯ СРЕДА РАССУЖДЕНИЙ")
        else:
            print("Неизвестная команда. Введите help.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ORIGIN — единая точка входа")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("setup", help="подготовить локальные каталоги и конфигурацию")
    sub.add_parser("doctor", help="проверить окружение и состояние модулей")
    sub.add_parser("platform", help="показать обнаруженную ОС, дистрибутив и графическую сессию")
    desktop = sub.add_parser("desktop", help="read-only статус и наблюдение рабочего стола")
    desktop_sub = desktop.add_subparsers(dest="desktop_command", required=True)
    desktop_sub.add_parser("status", help="показать фактические desktop capabilities")
    desktop_sub.add_parser("observe", help="прочитать метаданные окон без управления")
    sub.add_parser("run", help="запустить TUI")
    reason = sub.add_parser("reason", help="исполнить типизированный план рассуждения из JSON")
    reason.add_argument("request", type=Path, help="путь к request.json")
    sub.add_parser("capabilities", help="показать зарегистрированные reasoning-механизмы")
    trace = sub.add_parser("trace", help="показать сохранённую трассу задачи")
    trace.add_argument("task_id")
    trace.add_argument("--details", action="store_true", help="показать provenance и родительские связи")
    agents = sub.add_parser("agents", help="фабрика декларативных агентов")
    agents_sub = agents.add_subparsers(dest="agents_command", required=True)
    agents_sub.add_parser("list", help="список кандидатов")
    agents_create = agents_sub.add_parser("create", help="создать изолированного кандидата из JSON")
    agents_create.add_argument("spec", type=Path)
    agents_show = agents_sub.add_parser("show", help="подробности кандидата")
    agents_show.add_argument("candidate_id")
    agents_prepare = agents_sub.add_parser("prepare", help="проверить вход и подготовить typed reasoning request")
    agents_prepare.add_argument("agent_id")
    agents_prepare.add_argument("inputs", type=Path)
    agents_prepare.add_argument("operations", type=Path)
    agents_check_output = agents_sub.add_parser("check-output", help="проверить выход по активному контракту")
    agents_check_output.add_argument("agent_id")
    agents_check_output.add_argument("output", type=Path)
    agents_execute = agents_sub.add_parser("execute", help="исполнить активного агента через ReasoningEngine")
    agents_execute.add_argument("agent_id")
    agents_execute.add_argument("inputs", type=Path)
    agents_execute.add_argument("operations", type=Path)
    agents_execute.add_argument("output_bindings", type=Path)
    agents_validate = agents_sub.add_parser("validate", help="статически проверить и прогнать baseline")
    agents_validate.add_argument("candidate_id")
    agents_validate.add_argument("--actor", default="local_user")
    agents_approve = agents_sub.add_parser("approve", help="явно одобрить проверенного кандидата")
    agents_approve.add_argument("candidate_id")
    agents_approve.add_argument("--approved-by", required=True)
    agents_approve.add_argument("--note", required=True)
    agents_activate = agents_sub.add_parser("activate", help="активировать одобренную неизменяемую версию")
    agents_activate.add_argument("candidate_id")
    agents_activate.add_argument("--activated-by", required=True)
    agents_reject = agents_sub.add_parser("reject", help="отклонить кандидата")
    agents_reject.add_argument("candidate_id")
    agents_reject.add_argument("--rejected-by", required=True)
    agents_reject.add_argument("--reason", required=True)
    agents_rollback = agents_sub.add_parser("rollback", help="вернуть ранее активную версию")
    agents_rollback.add_argument("agent_id")
    agents_rollback.add_argument("--target-version", required=True)
    agents_rollback.add_argument("--rolled-back-by", required=True)
    agents_sub.add_parser("benchmarks", help="запустить доверенные baseline suites")
    agents_plan = agents_sub.add_parser("plan", help="подобрать агентов и предложить workflow без исполнения")
    agents_plan.add_argument("request", type=Path, help="путь к типизированному task request JSON")
    agents_show_plan = agents_sub.add_parser("show-plan", help="показать сохранённое предложение и его статус")
    agents_show_plan.add_argument("proposal_id")
    agents_approve_plan = agents_sub.add_parser("approve-plan", help="явно одобрить неизменённое предложение workflow")
    agents_approve_plan.add_argument("proposal_id")
    agents_approve_plan.add_argument("--approved-by", required=True)
    agents_approve_plan.add_argument("--note", default="Explicit user approval.")
    agents_reject_plan = agents_sub.add_parser("reject-plan", help="отклонить предложение workflow")
    agents_reject_plan.add_argument("proposal_id")
    agents_reject_plan.add_argument("--rejected-by", required=True)
    agents_reject_plan.add_argument("--reason", required=True)
    agents_cancel_plan = agents_sub.add_parser("cancel-plan", help="отменить предложение до начала исполнения")
    agents_cancel_plan.add_argument("proposal_id")
    agents_cancel_plan.add_argument("--cancelled-by", required=True)
    agents_cancel_plan.add_argument("--reason", required=True)
    agents_stop = agents_sub.add_parser("stop", help="независимо запросить STOP для running workflow")
    agents_stop.add_argument("workflow_id")
    agents_stop.add_argument("--requested-by", required=True)
    agents_stop.add_argument("--reason", required=True)
    agents_execute_plan = agents_sub.add_parser("execute-plan", help="исполнить только ранее одобренный workflow")
    agents_execute_plan.add_argument("proposal_id")
    agents_coordinate = agents_sub.add_parser("coordinate", help="низкоуровневый запуск явно предоставленного workflow JSON")
    agents_coordinate.add_argument("plan", type=Path, help="путь к workflow JSON")
    skills = sub.add_parser("skills", help="управление Markdown-скиллами")
    skills_sub = skills.add_subparsers(dest="skills_command", required=True)
    skills_import = skills_sub.add_parser("import", help="импортировать скилл в очередь проверки")
    skills_import.add_argument("path", type=Path)
    skills_sub.add_parser("list", help="показать реестр скиллов")
    skills_validate = skills_sub.add_parser("validate", help="проверить формат Markdown-скилла")
    skills_validate.add_argument("path", type=Path)
    skills_analyze = skills_sub.add_parser("analyze", help="разобрать Skill и сверить capabilities/политики")
    skills_analyze.add_argument("skill_id")
    skills_analyze.add_argument("--version")
    skills_propose = skills_sub.add_parser("propose", help="сформировать план интеграции")
    skills_propose.add_argument("skill_id")
    skills_propose.add_argument("--version")
    skills_build = skills_sub.add_parser("build-candidate", help="создать декларативный Skill candidate")
    skills_build.add_argument("skill_id")
    skills_build.add_argument("--version")
    skills_test = skills_sub.add_parser("test", help="выполнить статические проверки candidate")
    skills_test.add_argument("skill_id")
    skills_test.add_argument("--version")
    skills_test.add_argument("--actor", default="local_validator")
    skills_approve = skills_sub.add_parser("approve", help="одобрить проверенный Skill candidate")
    skills_approve.add_argument("skill_id")
    skills_approve.add_argument("--version")
    skills_approve.add_argument("--approved-by", required=True)
    skills_approve.add_argument("--note", required=True)
    skills_activate = skills_sub.add_parser("activate", help="активировать явно одобренный Skill")
    skills_activate.add_argument("skill_id")
    skills_activate.add_argument("--version")
    skills_activate.add_argument("--activated-by", required=True)
    skills_reject = skills_sub.add_parser("reject", help="отклонить Skill")
    skills_reject.add_argument("skill_id")
    skills_reject.add_argument("--version")
    skills_reject.add_argument("--rejected-by", required=True)
    skills_reject.add_argument("--reason", required=True)
    skills_deprecate = skills_sub.add_parser("deprecate", help="вывести active Skill из использования")
    skills_deprecate.add_argument("skill_id")
    skills_deprecate.add_argument("--version")
    skills_deprecate.add_argument("--deprecated-by", required=True)
    skills_deprecate.add_argument("--reason", required=True)
    skills_show = skills_sub.add_parser("show", help="показать lifecycle record Skill")
    skills_show.add_argument("skill_id")
    skills_show.add_argument("--version")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    if args.command is None or args.command == "run":
        return run_tui(root)
    if args.command == "platform":
        info = detect_host_environment()
        print(format_host_environment(info))
        print(f"Идентификатор ОС: {info['host']}")
        print(f"Дистрибутив: {info['distribution_id']}")
        print(f"Графическая сессия: {info['session_type']}")
        print(f"Kali Linux: {'да' if info['is_kali_linux'] else 'нет'}")
        print("Это только read-only обнаружение; управление ПК не запускалось.")
        return 0
    if args.command == "setup":
        created = setup(root)
        print("Подготовка завершена." if not created else "Созданы: " + ", ".join(created))
        print("Системные пакеты и настройки ОС не изменялись.")
        return 0
    if args.command == "doctor":
        setup(root)
        results = doctor(root)
        for name, ok, detail in results:
            print(f"{'[OK]' if ok else '[--]'} {name}: {detail}")
        return 0 if all(ok or name in {"Reasoning Engine", "Управление ПК"} for name, ok, _ in results) else 1
    if args.command == "capabilities":
        for item in CapabilityRegistry().list():
            print(f"{item.capability_id} v{item.version} — {item.description_ru}; аргументы: {', '.join(item.required_arguments)}")
        return 0
    if args.command == "trace":
        try:
            setup(root)
            with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                task = store.get_task(args.task_id)
                if task is None:
                    print("Задача не найдена.", file=sys.stderr)
                    return 2
                print(_task_trace_text(store, args.task_id, details=args.details))
            return 0
        except (ReasoningError, RuntimeError, ValueError) as exc:
            print(f"Ошибка трассы: {exc}", file=sys.stderr)
            return 2
    if args.command == "reason":
        try:
            setup(root)
            request_path = args.request.expanduser()
            if not request_path.is_absolute():
                request_path = root / request_path
            request = json.loads(request_path.read_text(encoding="utf-8"))
            with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                renderer = StreamRenderer()
                result = ReasoningEngine(store).execute(request, on_event=renderer.render)
                for graph in store.list_task_graphs(result.task_id):
                    print("\n".join(render_graph(
                        graph, store.list_operations(task_id=result.task_id),
                        store.list_verifications(task_id=result.task_id),
                    )))
            print(f"Задача {result.task_id}: {result.status.value}")
            for node_id, output in result.outputs.items():
                print(f"РЕЗУЛЬТАТ {node_id}: {json.dumps(output, ensure_ascii=False, indent=2)}")
            return 0
        except (OSError, json.JSONDecodeError, ReasoningError, ValueError, RuntimeError) as exc:
            print(f"Ошибка reasoning: {exc}", file=sys.stderr)
            return 2
    if args.command == "agents":
        try:
            setup(root)
            if args.agents_command == "benchmarks":
                report = run_regression_suite(root)
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 0 if report["success"] else 1
            with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                factory = AgentFactory(root, store)
                planner = AgentPlanner(root, store, factory=factory)
                if args.agents_command == "plan":
                    request_path = args.request.expanduser()
                    if not request_path.is_absolute():
                        request_path = root / request_path
                    request = json.loads(request_path.read_text(encoding="utf-8"))
                    renderer = StreamRenderer()
                    proposal = planner.propose(request, on_event=renderer.render)
                    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if proposal.status is AgentPlanStatus.PROPOSED else 1
                elif args.agents_command == "show-plan":
                    proposal = planner.get_proposal(args.proposal_id)
                    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
                    return 0
                elif args.agents_command == "approve-plan":
                    proposal = planner.approve(
                        args.proposal_id, approved_by=args.approved_by, note=args.note,
                    )
                    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
                    return 0
                elif args.agents_command == "reject-plan":
                    proposal = planner.reject(
                        args.proposal_id, rejected_by=args.rejected_by, reason=args.reason,
                    )
                    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
                    return 0
                elif args.agents_command == "cancel-plan":
                    proposal = planner.cancel(
                        args.proposal_id, cancelled_by=args.cancelled_by, reason=args.reason,
                    )
                    print(json.dumps(proposal.to_dict(), ensure_ascii=False, indent=2))
                    return 0
                elif args.agents_command == "stop":
                    result = planner.stop_controller.request_stop(
                        args.workflow_id, requested_by=args.requested_by, reason=args.reason,
                    )
                    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if result.accepted else 1
                elif args.agents_command == "execute-plan":
                    renderer = StreamRenderer()
                    result = _run_with_stop_signals(
                        lambda cancellation: planner.execute_approved(
                            args.proposal_id, on_event=renderer.render, cancellation=cancellation,
                        )
                    )
                    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if result.status is AgentWorkflowStatus.SUCCEEDED else 1
                elif args.agents_command == "coordinate":
                    plan_path = args.plan.expanduser()
                    if not plan_path.is_absolute():
                        plan_path = root / plan_path
                    plan = json.loads(plan_path.read_text(encoding="utf-8"))
                    renderer = StreamRenderer()
                    result = _run_with_stop_signals(
                        lambda cancellation: AgentCoordinator(root, store, factory=factory).execute(
                            plan, on_event=renderer.render, cancellation=cancellation,
                        )
                    )
                    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if result.status is AgentWorkflowStatus.SUCCEEDED else 1
                elif args.agents_command == "list":
                    candidates = factory.list_candidates()
                    if not candidates:
                        print("Кандидатов пока нет.")
                    for candidate in candidates:
                        print(
                            f"{candidate.candidate_id} | {candidate.spec.agent_id} "
                            f"v{candidate.spec.version} | {candidate.status.value} "
                            f"| sha256={candidate.spec.spec_sha256[:12]}"
                        )
                elif args.agents_command == "create":
                    spec_path = args.spec.expanduser()
                    if not spec_path.is_absolute():
                        spec_path = root / spec_path
                    candidate = factory.create_candidate(load_agent_spec(spec_path))
                    print(f"Кандидат: {candidate.candidate_id}")
                    print(f"Статус: {candidate.status.value}")
                    print(f"SHA-256 спецификации: {candidate.spec.spec_sha256}")
                    print("Код не исполнялся; активный runtime не изменён.")
                elif args.agents_command == "show":
                    candidate = factory.get_candidate(args.candidate_id)
                    print(json.dumps(candidate.to_dict(), ensure_ascii=False, indent=2))
                elif args.agents_command == "prepare":
                    inputs_path = args.inputs.expanduser()
                    operations_path = args.operations.expanduser()
                    if not inputs_path.is_absolute():
                        inputs_path = root / inputs_path
                    if not operations_path.is_absolute():
                        operations_path = root / operations_path
                    inputs = json.loads(inputs_path.read_text(encoding="utf-8"))
                    operations = json.loads(operations_path.read_text(encoding="utf-8"))
                    request = factory.prepare_execution_request(args.agent_id, inputs, operations)
                    print(json.dumps(request, ensure_ascii=False, indent=2))
                elif args.agents_command == "check-output":
                    output_path = args.output.expanduser()
                    if not output_path.is_absolute():
                        output_path = root / output_path
                    output = json.loads(output_path.read_text(encoding="utf-8"))
                    checked = factory.validate_agent_output(args.agent_id, output)
                    print(json.dumps({"valid": True, "output": checked}, ensure_ascii=False, indent=2))
                elif args.agents_command == "execute":
                    inputs_path = args.inputs.expanduser()
                    operations_path = args.operations.expanduser()
                    bindings_path = args.output_bindings.expanduser()
                    if not inputs_path.is_absolute():
                        inputs_path = root / inputs_path
                    if not operations_path.is_absolute():
                        operations_path = root / operations_path
                    if not bindings_path.is_absolute():
                        bindings_path = root / bindings_path
                    inputs = json.loads(inputs_path.read_text(encoding="utf-8"))
                    operations = json.loads(operations_path.read_text(encoding="utf-8"))
                    output_bindings = json.loads(bindings_path.read_text(encoding="utf-8"))
                    renderer = StreamRenderer()
                    result = AgentRuntime(root, store, factory=factory).execute(
                        args.agent_id, inputs, operations, output_bindings,
                        on_event=renderer.render,
                    )
                    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if result.status is AgentExecutionStatus.SUCCEEDED else 1
                elif args.agents_command == "validate":
                    candidate = factory.validate_candidate(args.candidate_id, actor=args.actor)
                    print(json.dumps(candidate.to_dict(), ensure_ascii=False, indent=2))
                    return 0 if candidate.status is CandidateStatus.TESTED else 1
                elif args.agents_command == "approve":
                    candidate = factory.approve_candidate(
                        args.candidate_id, approved_by=args.approved_by, note=args.note,
                    )
                    print(f"Одобрен: {candidate.candidate_id} | {candidate.status.value} | {candidate.approved_by}")
                elif args.agents_command == "activate":
                    candidate = factory.activate_candidate(
                        args.candidate_id, activated_by=args.activated_by,
                    )
                    print(f"Активирован: {candidate.spec.agent_id} v{candidate.spec.version}")
                    print(f"Статус кандидата: {candidate.status.value}")
                elif args.agents_command == "reject":
                    candidate = factory.reject_candidate(
                        args.candidate_id, rejected_by=args.rejected_by, reason=args.reason,
                    )
                    print(f"Отклонён: {candidate.candidate_id} | {candidate.status.value}")
                elif args.agents_command == "rollback":
                    pointer = factory.rollback_agent(
                        args.agent_id, target_version=args.target_version,
                        rolled_back_by=args.rolled_back_by,
                    )
                    print(json.dumps(pointer, ensure_ascii=False, indent=2))
            return 0
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Ошибка агентной системы: {exc}", file=sys.stderr)
            return 2
    if args.command == "desktop":
        try:
            adapter = create_desktop_adapter()
            if args.desktop_command == "status":
                print(json.dumps(adapter.capability_report().to_dict(), ensure_ascii=False, indent=2))
                return 0
            snapshot = adapter.observe_desktop()
            print(json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2))
            return 0 if snapshot.status in {CapabilityStatus.AVAILABLE, CapabilityStatus.DEGRADED} else 1
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Ошибка desktop observer: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
    if args.command == "skills":
        try:
            if args.skills_command == "import":
                setup(root)
                with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                    record = SkillManager(root, store).import_skill(args.path)
                print(f"Импортирован: {record['id']} v{record['version']} ({record['status']}); SHA-256: {record['sha256']}")
                print("Скилл зарегистрирован как ожидающий проверки. Его инструкции и код не исполнялись.")
                return 0
            if args.skills_command == "validate":
                content = args.path.expanduser().read_text(encoding="utf-8")
                parsed = parse_skill_document(content)
                missing = [
                    section for section in REQUIRED_SKILL_SECTIONS
                    if not parsed.sections.get(section, "").strip()
                ]
                report = {
                    "skill_id": parsed.metadata["id"],
                    "version": parsed.metadata["version"],
                    "source_bytes": len(content.encode("utf-8")),
                    "sections_present": sorted(
                        name for name, body in parsed.sections.items() if body.strip()
                    ),
                    "missing_required_sections": missing,
                    "code_fence_count": parsed.code_fence_count,
                    "external_links": list(parsed.external_links),
                    "embedded_html": parsed.has_embedded_html,
                    "untrusted_content": True,
                    "executed_content": False,
                }
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 0 if not missing else 1
            setup(root)
            with SQLiteStore(root / "data" / "origin.sqlite3") as store:
                manager = SkillManager(root, store)
                actor = getattr(args, "actor", "local_user")
                if args.skills_command == "list":
                    for item in manager.list_skills():
                        print(f"{item['id']} | {item['name']} | {item['version']} | {item.get('status', 'pending_review')}")
                elif args.skills_command == "show":
                    result = manager.show_skill(args.skill_id, args.version)
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif args.skills_command == "analyze":
                    result = manager.analyze_skill(args.skill_id, args.version, actor=actor)
                    print(json.dumps(result["analysis"], ensure_ascii=False, indent=2))
                elif args.skills_command == "propose":
                    result = manager.propose_integration(args.skill_id, args.version, actor=actor)
                    print(json.dumps(result["proposal"], ensure_ascii=False, indent=2))
                    return 0 if result["proposal"]["status"] == "ready" else 1
                elif args.skills_command == "build-candidate":
                    result = manager.build_candidate(args.skill_id, args.version, actor=actor)
                    print(json.dumps(result["candidate"], ensure_ascii=False, indent=2))
                elif args.skills_command == "test":
                    result = manager.test_candidate(args.skill_id, args.version, actor=actor)
                    print(json.dumps(result["test_report"], ensure_ascii=False, indent=2))
                elif args.skills_command == "approve":
                    result = manager.approve_candidate(
                        args.skill_id, approved_by=args.approved_by, note=args.note,
                        version=args.version,
                    )
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif args.skills_command == "activate":
                    result = manager.activate_skill(
                        args.skill_id, activated_by=args.activated_by, version=args.version,
                    )
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif args.skills_command == "reject":
                    result = manager.reject_skill(
                        args.skill_id, rejected_by=args.rejected_by,
                        reason=args.reason, version=args.version,
                    )
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif args.skills_command == "deprecate":
                    result = manager.deprecate_skill(
                        args.skill_id, deprecated_by=args.deprecated_by,
                        reason=args.reason, version=args.version,
                    )
                    print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Ошибка Skill Manager: {exc}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
