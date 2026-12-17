import json
import os
import stat
import tempfile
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


def _canonical_memory_path(path):
    return Path(path).expanduser().resolve()


def _thread_lock_for(path):
    key = str(_canonical_memory_path(path))
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(key, threading.RLock())


def _atomic_write_json(path, data):
    """Atomically replace a JSON file using a unique temp file beside it."""
    path = _canonical_memory_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    existing_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    fd, temporary_name = tempfile.mkstemp(
        prefix="." + path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )
    temporary = Path(temporary_name)
    try:
        if existing_mode is not None:
            os.chmod(temporary, existing_mode)
    except Exception:
        os.close(fd)
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name == "posix":
            try:
                directory_fd = os.open(str(path.parent), os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                # Directory fsync is not supported by every POSIX filesystem.
                pass
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


@contextmanager
def memory_transaction(path):
    """Serialize read-modify-write operations for one canonical memory path.

    Uses a per-path reentrant thread lock and a process-wide OS file lock using fcntl on POSIX or msvcrt on Windows.
    Nested transactions for the same canonical path in one thread fail fast:
    they do not provide isolation, independent commit, or rollback semantics.
    """
    path = _canonical_memory_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path)
    thread_lock = _thread_lock_for(path)

    with thread_lock:
        active = getattr(_TRANSACTION_STATE, "active", None)
        if active is None:
            active = {}
            _TRANSACTION_STATE.active = active

        if key in active:
            raise RuntimeError(
                "Nested memory transactions for the same path are not supported."
            )

        lock_path = path.with_suffix(path.suffix + ".lock")
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            lock_backend = None
            if os.name == "posix":
                try:
                    import fcntl
                except ImportError as error:
                    raise RuntimeError(
                        "Safe multiprocess memory locking requires fcntl on this platform."
                    ) from error
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                lock_backend = ("fcntl", fcntl)
            elif os.name == "nt":
                try:
                    import msvcrt
                except ImportError as error:
                    raise RuntimeError(
                        "Safe multiprocess memory locking requires msvcrt on Windows."
                    ) from error
                lock_file.seek(0, os.SEEK_END)
                if lock_file.tell() == 0:
                    lock_file.write("\0")
                    lock_file.flush()
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
                lock_backend = ("msvcrt", msvcrt)
            else:
                raise RuntimeError(
                    "Safe multiprocess memory locking is unsupported on this platform."
                )

            active[key] = 1
            try:
                yield path
            finally:
                active.pop(key, None)
                if lock_backend[0] == "fcntl":
                    lock_backend[1].flock(lock_file.fileno(), lock_backend[1].LOCK_UN)
                else:
                    lock_file.seek(0)
                    lock_backend[1].locking(lock_file.fileno(), lock_backend[1].LK_UNLCK, 1)


def _empty_memory():
    return {
        "project": "Kiu Evolution Engine",
        "version": "1.1.0",
        "history": [],
        "decisions": [],
        "confirmed_rules": [],
        "ai_roles": {},
        "important_principles": [],
        "decision_events": [],
    }


def initialize_project_memory(memory_file=None):
    """Create a new memory file only through an explicit initialization call."""
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    with memory_transaction(path) as locked_path:
        if locked_path.exists():
            raise FileExistsError("Project memory already exists: " + str(locked_path))
        _atomic_write_json(locked_path, _empty_memory())
    return path


def _read_memory(path):
    if not path.exists():
        raise FileNotFoundError(
            "Project memory is missing; explicit initialization is required: " + str(path)
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Project memory root must be a JSON object.")
    if not isinstance(data.get("history", []), list):
        raise ValueError("Project memory history must be a list.")
    if not isinstance(data.get("decisions", []), list):
        raise ValueError("Project memory decisions must be a list.")
    for field in ("history", "decisions", "decision_events"):
        values = data.get(field, [])
        if not isinstance(values, list):
            raise ValueError("Project memory " + field + " must be a list.")
        if any(not isinstance(item, dict) for item in values):
            raise ValueError("Every project memory " + field + " entry must be an object.")
    return data


def load_project_memory(memory_file=None, history_limit=DEFAULT_HISTORY_LIMIT):
    path = Path(memory_file) if memory_file else DEFAULT_MEMORY_FILE
    if history_limit is None or isinstance(history_limit, bool) or not isinstance(history_limit, int) or history_limit < 0:
        raise ValueError("history_limit must be a non-negative integer.")
    try:
        data = _read_memory(path)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        warning = (
            "Project memory file is missing; explicit initialization is required."
            if isinstance(error, FileNotFoundError)
            else "Project memory could not be loaded."
        )
        return {
            "warning": warning,
            "error": type(error).__name__,
            "history": [],
            "decisions": [],
            "memory_available": False,
        }

    history = data.get("history", [])
    included = history[-history_limit:] if history_limit > 0 else []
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
    with memory_transaction(path) as path:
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
        existing = next(
            (item for item in history if item.get("task_id") == record["task_id"]),
            None,
        )
        if existing is None:
            history.append(record)
            saved_record = record
        else:
            if existing.get("task") != record["task"]:
                raise ValueError(
                    "Task ID collision: existing history belongs to a different task."
                )
            # A retry for the same task updates its metadata instead of duplicating history.
            record["completed_at"] = existing.get("completed_at", record["completed_at"])
            existing.update(record)
            saved_record = existing

        _atomic_write_json(path, data)
        return saved_record
