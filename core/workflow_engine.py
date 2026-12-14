import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
WORKFLOW_FILE = BASE / "config" / "workflow.json"

def load_workflow():
    return json.loads(WORKFLOW_FILE.read_text(encoding="utf-8"))

def get_stage(stage_id):
    workflow = load_workflow()
    for stage in workflow["stages"]:
        if stage["id"] == stage_id:
            return stage
    raise ValueError("Invalid stage")

def get_all_stages():
    return load_workflow()["stages"]

def next_stage(stage_id):
    if stage_id >= 5:
        return None
    return get_stage(stage_id + 1)

def show_workflow():
    for stage in get_all_stages():
        print(str(stage["id"]) + ". " + stage["name"])
        print("Participants:", ", ".join(stage["participants"]))
        print("Rule:", stage["rule"])
        print()

if __name__ == "__main__":
    show_workflow()
