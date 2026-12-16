import json
import os
import sys
from pathlib import Path

try:
    from .task_manager import create_task, update_task
    from .workflow_engine import get_all_stages
    from .workflow_runner import run_workflow
    from .report_builder import build_report, save_report
    from .project_memory import load_project_memory, append_task_record
except ImportError:
    from task_manager import create_task, update_task
    from workflow_engine import get_all_stages
    from workflow_runner import run_workflow
    from report_builder import build_report, save_report
    from project_memory import load_project_memory, append_task_record

BASE = Path(__file__).resolve().parent.parent


def load_memory():
    return load_project_memory()


def prepare_task(task):
    memory = load_memory()
    record = create_task(task)
    try:
        workflow_results = run_workflow(task)
        final_report = build_report(task, workflow_results, project_memory=memory)
        status = "completed_with_errors" if final_report.get("errors") else "completed"
        stage = 5
    except Exception as error:
        status = "failed"
        stage = 0
        final_report = {
            "report_version": "1.1.1",
            "task": task,
            "mode": os.getenv("KIU_MODE", "mock").strip().lower(),
            "stages_completed": 0,
            "model_stages_completed": 0,
            "model_stages_total": 0,
            "model_stages_simulated": 0,
            "model_stages_with_simulation": 0,
            "final_report_generated": True,
            "semantic_synthesis_status": "not_run",
            "model_contributions": {},
            "errors": [{
                "model": "Coordinator",
                "stage": 0,
                "error": type(error).__name__ + ": " + str(error),
            }],
            "approval": {"required": True, "status": "waiting_for_user", "approved": False},
            "project_memory": {
                "available": memory.get("memory_available", False),
                "warning": memory.get("warning"),
            },
            "quality_control": {
                "automatic_user_approval": False,
                "decision_ledger_requires_explicit_user_action": True,
            },
        }
    final_report["task_id"] = record["task_id"]
    report_file = save_report(final_report, record["task_id"])
    update_task(record["task_id"], status=status, stage=stage)
    append_task_record({
        "task_id": record["task_id"],
        "task": task,
        "status": status,
        "mode": final_report.get("mode", "unknown"),
        "report_version": final_report.get("report_version", "1.0.0"),
        "report_path": str(report_file),
        "models": list(final_report.get("model_contributions", {}).keys()),
    })
    return {
        "task": record,
        "status": status,
        "mode": final_report.get("mode", "unknown"),
        "project_memory": memory,
        "workflow": get_all_stages(),
        "stages_completed": final_report.get("model_stages_completed", final_report.get("stages_completed", 0)),
        "model_stages_completed": final_report.get("model_stages_completed", 0),
        "model_stages_total": final_report.get("model_stages_total", 0),
        "model_stages_simulated": final_report.get("model_stages_simulated", 0),
        "model_stages_with_simulation": final_report.get("model_stages_with_simulation", 0),
        "semantic_synthesis_status": final_report.get("semantic_synthesis_status", "unknown"),
        "final_report": final_report,
        "approval_required": True,
        "report_saved": str(report_file),
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("请在命令后输入任务内容")
    task = " ".join(sys.argv[1:])
    result = prepare_task(task)
    output_file = BASE / "reports" / "latest_coordinator.json"
    output_file.parent.mkdir(exist_ok=True)
    output_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("KIU EVOLUTION ENGINE COORDINATOR v1.0")
    print("Task:", result["task"]["task"])
    print("Status:", result["status"])
    print("Mode:", result["mode"])
    print("Stages completed:", result["stages_completed"])
    print("Approval required:", result["approval_required"])
    print("Final report:", result["report_saved"])
    print("Coordinator report:", output_file)
    print("Project memory updated: execution record saved; no decision auto-approved")
    print("COORDINATOR TEST COMPLETED")
