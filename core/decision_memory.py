import json
import uuid
from pathlib import Path
from datetime import datetime, timezone

try:
    from .project_memory import DEFAULT_MEMORY_FILE, _atomic_write_json, _read_memory, memory_transaction
except ImportError:
    from project_memory import DEFAULT_MEMORY_FILE, _atomic_write_json, _read_memory, memory_transaction


def _now():
    return datetime.now(timezone.utc).isoformat()


def _write_memory(path, data):
    _atomic_write_json(path, data)


def _append_event(data, event_type, decision, actor, note=""):
    if actor is not None and not isinstance(actor, str):
        raise ValueError("Decision actor must be a string when provided.")
    events = data.setdefault("decision_events", [])
    if not isinstance(events, list):
        raise ValueError("Project memory decision_events must be a list.")
    events.append({
        "event_id": "DEVT-" + uuid.uuid4().hex[:12].upper(),
        "event_type": event_type,
        "decision_id": decision["decision_id"],
        "title": decision["title"],
        "status": decision["status"],
        "actor": str(actor).strip() if actor else None,
        "note": str(note).strip(),
        "occurred_at": _now(),
    })


def list_decision_events(memory_file=None, limit=50):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    data = _read_memory(path)
    events = data.get("decision_events", [])
    if not isinstance(events, list):
        raise ValueError("Project memory decision_events must be a list.")
    if limit is None:
        return events
    if limit <= 0:
        return []
    return events[-limit:]


def list_decisions(memory_file=None, status=None):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    data = _read_memory(path)
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("Project memory decisions must be a list.")
    if status:
        decisions = [item for item in decisions if item.get("status") == status]
    return decisions


def propose_decision(title, rationale="", source_task_id=None, memory_file=None, actor=None):
    title = str(title).strip()
    if not title:
        raise ValueError("Decision title cannot be empty.")
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    if actor is not None and not isinstance(actor, str):
        raise ValueError("Decision actor must be a string when provided.")
    with memory_transaction(path) as path:
        data = _read_memory(path)
        data["version"] = "1.1.0"
        decisions = data.setdefault("decisions", [])
        if not isinstance(decisions, list):
            raise ValueError("Project memory decisions must be a list.")
        now = _now()
        record = {
            "decision_id": "DEC-" + uuid.uuid4().hex[:12].upper(),
            "title": title,
            "rationale": str(rationale).strip(),
            "source_task_id": source_task_id,
            "status": "pending",
            "approved": False,
            "created_at": now,
            "updated_at": now,
            "actor": None,
            "resolution_note": "Pending explicit user decision.",
        }
        decisions.append(record)
        _append_event(data, "proposed", record, actor, record["resolution_note"])
        _write_memory(path, data)
        return record


def resolve_decision(decision_id, status, actor, note="", memory_file=None):
    if status not in ("confirmed", "rejected"):
        raise ValueError("Decision status must be confirmed or rejected.")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("An explicit user actor string is required.")
    actor = actor.strip()
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    with memory_transaction(path) as path:
        data = _read_memory(path)
        decisions = data.setdefault("decisions", [])
        if not isinstance(decisions, list):
            raise ValueError("Project memory decisions must be a list.")
        for item in decisions:
            if item.get("decision_id") == decision_id:
                if item.get("status") != "pending":
                    raise ValueError("Only pending decisions can be resolved.")
                item.update({
                    "status": status,
                    "approved": status == "confirmed",
                    "actor": actor,
                    "resolution_note": str(note).strip(),
                    "updated_at": _now(),
                })
                _append_event(data, status, item, actor, note)
                _write_memory(path, data)
                return item
    raise KeyError("Decision not found: " + str(decision_id))
