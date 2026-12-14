
import json
import sys
from pathlib import Path

try:
    from .task_manager import create_task
    from .workflow_engine import get_all_stages
    from .workflow_runner import run_workflow
    from .report_builder import build_report, save_report
except ImportError:
    from task_manager import create_task
    from workflow_engine import get_all_stages
    from workflow_runner import run_workflow
    from report_builder import build_report, save_report


BASE = Path(__file__).resolve().parent.parent
MEMORY = BASE / "memory" / "project_history.json"


def load_memory():
    if not MEMORY.exists():
        return {
            "warning": "Project memory file is missing."
        }

    return json.loads(
        MEMORY.read_text(encoding="utf-8")
    )


def prepare_task(task):
    memory = load_memory()

    record = create_task(task)

    workflow_results = run_workflow(task)

    final_report = build_report(
        task,
        workflow_results
    )

    report_file = save_report(final_report)

    result = {
        "task": record,
        "status": "mock_completed",
        "mode": "MOCK",
        "project_memory": memory,
        "workflow": get_all_stages(),
        "stages_completed": len(workflow_results),
        "final_report": final_report,
        "approval_required": True,
        "report_saved": str(report_file)
    }

    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("请在命令后输入任务内容")

    task = " ".join(sys.argv[1:])

    result = prepare_task(task)

    output_file = BASE / "reports" / "latest_coordinator.json"
    output_file.parent.mkdir(exist_ok=True)

    output_file.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("KIU EVOLUTION ENGINE COORDINATOR v0.3")
    print("Task:", result["task"]["task"])
    print("Status:", result["status"])
    print("Mode:", result["mode"])
    print("Stages completed:", result["stages_completed"])
    print("Approval required:", result["approval_required"])
    print("Final report:", result["report_saved"])
    print("Coordinator report:", output_file)
    print("COORDINATOR TEST COMPLETED")
