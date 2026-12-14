import json
import sys
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent.parent
TASKS = BASE / "tasks"
TASKS.mkdir(exist_ok=True)

def create_task(task):
    task_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    data = {"task_id": task_id, "task": task, "status": "pending", "stage": 1, "participants": ["ChatGPT", "Gemini", "Claude"]}
    (TASKS / (task_id + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data

def list_tasks():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(TASKS.glob("*.json"))]

def update_task(task_id, status=None, stage=None):
    path = TASKS / (task_id + ".json")
    if not path.exists():
        raise FileNotFoundError("Task not found: " + task_id)
    data = json.loads(path.read_text(encoding="utf-8"))
    if status is not None:
        data["status"] = status
    if stage is not None:
        data["stage"] = stage
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python core/task_manager.py create|list|update ...")
        sys.exit(1)
    action = sys.argv[1]
    if action == "create":
        result = create_task(" ".join(sys.argv[2:]))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif action == "list":
        print(json.dumps(list_tasks(), ensure_ascii=False, indent=2))
    elif action == "update" and len(sys.argv) >= 5:
        result = update_task(sys.argv[2], sys.argv[3], int(sys.argv[4]))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("Invalid command")
        sys.exit(1)
