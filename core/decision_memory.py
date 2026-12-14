import json
import os
import uuid
from pathlib import Path
from datetime import datetime, timezone

try:
    from .project_memory import DEFAULT_MEMORY_FILE, _read_memory
except ImportError:
    from project_memory import DEFAULT_MEMORY_FILE, _read_memory


def _write_memory(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def list_decisions(memory_file=None, status=None):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    data = _read_memory(path)
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("Project memory decisions must be a list.")
    if status:
        decisions = [item for item in decisions if item.get("status") == status]
    return decisions


def propose_decision(title, rationale="", source_task_id=None, memory_file=None):
    title = str(title).strip()
    if not title:
        raise ValueError("Decision title cannot be empty.")
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    data = _read_memory(path)
    data["version"] = "1.0.0"
    decisions = data.setdefault("decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("Project memory decisions must be a list.")
    record = {
        "decision_id": "DEC-" + uuid.uuid4().hex[:12].upper(),
        "title": title,
        "rationale": str(rationale).strip(),
        "source_task_id": source_task_id,
        "status": "pending",
        "approved": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "actor": None,
        "resolution_note": "Pending explicit user decision.",
    }
    decisions.append(record)
    _write_memory(path, data)
    return record


def resolve_decision(decision_id, status, actor, note="", memory_file=None):
    if status not in ("confirmed", "rejected"):
        raise ValueError("Decision status must be confirmed or rejected.")
    actor = str(actor).strip()
    if not actor:
        raise ValueError("An explicit user actor is required.")
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    data = _read_memory(path)
    decisions = data.setdefault("decisions", [])
    for item in decisions:
        if item.get("decision_id") == decision_id:
            if item.get("status") != "pending":
                raise ValueError("Only pending decisions can be resolved.")
            item.update({
                "status": status,
                "approved": status == "confirmed",
                "actor": actor,
                "resolution_note": str(note).strip(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            _write_memory(path, data)
            return item
    raise KeyError("Decision not found: " + str(decision_id))
