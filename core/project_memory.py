import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DEFAULT_MEMORY_FILE = BASE / "memory" / "project_history.json"
DEFAULT_HISTORY_LIMIT = 50

_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS = {}
_TRANSACTION_STATE = threading.local()


def _thread_lock_for(path):
    key = str(Path(path).resolve())
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(key, threading.RLock())


@contextmanager
def memory_transaction(path):
    """Serialize read-modify-write operations for one canonical memory path.

    Uses a per-path reentrant thread lock and a process-wide OS file lock where
    fcntl is available. Nested transactions in the same thread reuse the outer
    file lock instead of opening and flocking a second file descriptor.
    """
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path)
    thread_lock = _thread_lock_for(path)

    with thread_lock:
        active = getattr(_TRANSACTION_STATE, "active", None)
        if active is None:
            active = {}
            _TRANSACTION_STATE.active = active

        if key in active:
            active[key] += 1
            try:
                yield
            finally:
                active[key] -= 1
            return

        lock_path = path.with_suffix(path.suffix + ".lock")
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            try:
                import fcntl
            except ImportError:
                fcntl = None

            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)

            active[key] = 1
            try:
                yield
            finally:
                active.pop(key, None)
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _read_memory(path):
    if not path.exists():
        return {
            "project": "Kiu Evolution Engine",
            "version": "1.1.0",
            "history": [],
            "decisions": [],
            "confirmed_rules": [],
            "ai_roles": {},
            "important_principles": [],
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Project memory root must be a JSON object.")
    if not isinstance(data.get("history", []), list):
        raise ValueError("Project memory history must be a list.")
    if not isinstance(data.get("decisions", []), list):
        raise ValueError("Project memory decisions must be a list.")
    return data


def load_project_memory(memory_file=None, history_limit=DEFAULT_HISTORY_LIMIT):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    try:
        data = _read_memory(path)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        return {
            "warning": "Project memory could not be loaded.",
            "error": type(error).__name__,
            "history": [],
            "decisions": [],
            "memory_available": False,
        }

    history = data.get("history", [])
    included = history[-history_limit:] if history_limit else []
    result = dict(data)
    result["history"] = included
    result["history_metadata"] = {
        "available_entries": len(history),
        "included_entries": len(included),
        "older_entries_omitted": max(0, len(history) - len(included)),
        "limit": history_limit,
    }
    decisions = data.get("decisions", [])
    result["decision_metadata"] = {
        "available_entries": len(decisions),
        "pending": sum(1 for item in decisions if item.get("status") == "pending"),
        "confirmed": sum(1 for item in decisions if item.get("status") == "confirmed"),
        "rejected": sum(1 for item in decisions if item.get("status") == "rejected"),
    }
    result["memory_available"] = True
    return result


def append_task_record(task_record, memory_file=None):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    with memory_transaction(path):
        data = _read_memory(path)
        data["version"] = "1.1.0"
        data.setdefault("decisions", [])
        history = data.setdefault("history", [])
        if not isinstance(history, list):
            raise ValueError("Project memory history must be a list.")

        record = {
            "record_type": "task_execution",
            "task_id": task_record["task_id"],
            "task": task_record["task"],
            "completed_at": task_record.get(
                "completed_at", datetime.now(timezone.utc).isoformat()
            ),
            "status": task_record.get("status", "completed"),
            "mode": task_record.get("mode", "unknown"),
            "report_version": task_record.get("report_version", "unknown"),
            "report_path": task_record.get("report_path"),
            "models": task_record.get("models", []),
            "approval_status": "waiting_for_user",
            "approved": False,
            "decisions_confirmed": [],
            "note": (
                "Execution metadata only. Model recommendations are not "
                "confirmed decisions and require explicit user approval."
            ),
        }
        history.append(record)

        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
        return record
