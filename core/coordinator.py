import json
import os
import sys
from pathlib import Path

try:
    from .task_manager import create_task, update_task
    from .workflow_engine import get_all_stages
    from .workflow_runner import run_workflow
    from .report_builder import REPORT_VERSION, build_report, save_report
    from .project_memory import load_project_memory, append_task_record
except ImportError:
    from task_manager import create_task, update_task
    from workflow_engine import get_all_stages
    from workflow_runner import run_workflow
    from report_builder import REPORT_VERSION, build_report, save_report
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
            "report_version": REPORT_VERSION,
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

    task_id = record["task_id"]
    final_report["task_id"] = task_id
    if not isinstance(final_report.get("errors"), list):
        final_report["errors"] = []
    post_processing_errors = []
    report_file = None

    try:
        report_file = save_report(final_report, task_id)
    except Exception as error:
        post_processing_errors.append({
            "stage": "save_initial_report",
            "error": type(error).__name__ + ": " + str(error),
        })
        if status != "failed":
            status = "completed_with_errors"

    try:
        update_task(task_id, status=status, stage=stage)
    except Exception as error:
        post_processing_errors.append({
            "stage": "update_task_status",
            "error": type(error).__name__ + ": " + str(error),
        })
        if status != "failed":
            status = "completed_with_errors"

    try:
        append_task_record({
            "task_id": task_id,
            "task": task,
            "status": status,
            "mode": final_report.get("mode", "unknown"),
            "report_version": final_report.get("report_version", REPORT_VERSION),
            "report_path": str(report_file) if report_file else None,
            "models": list(final_report.get("model_contributions", {}).keys()),
        })
    except Exception as error:
        post_processing_errors.append({
            "stage": "append_project_memory",
            "error": type(error).__name__ + ": " + str(error),
        })
        if status != "failed":
            status = "completed_with_errors"

    if post_processing_errors:
        final_report["post_processing_errors"] = list(post_processing_errors)
        final_report["errors"].extend({
            "model": "Coordinator",
            "stage": item["stage"],
            "error": item["error"],
        } for item in post_processing_errors)
        final_report["status"] = status

        try:
            update_task(task_id, status=status, stage=stage)
        except Exception as error:
            detail = {
                "stage": "update_task_status_retry",
                "error": type(error).__name__ + ": " + str(error),
            }
            post_processing_errors.append(detail)
            final_report["post_processing_errors"] = list(post_processing_errors)
            final_report["errors"].append({
                "model": "Coordinator",
                "stage": detail["stage"],
                "error": detail["error"],
            })

        try:
            report_file = save_report(final_report, task_id)
        except Exception as error:
            detail = {
                "stage": "save_final_report",
                "error": type(error).__name__ + ": " + str(error),
            }
            post_processing_errors.append(detail)
            final_report["post_processing_errors"] = list(post_processing_errors)
            final_report["errors"].append({
                "model": "Coordinator",
                "stage": detail["stage"],
                "error": detail["error"],
            })

        # Re-upsert once after post-processing so retries repair report_path/status
        # without creating a duplicate history entry for this task_id.
        try:
            append_task_record({
                "task_id": task_id,
                "task": task,
                "status": status,
                "mode": final_report.get("mode", "unknown"),
                "report_version": final_report.get("report_version", REPORT_VERSION),
                "report_path": str(report_file) if report_file else None,
                "models": list(final_report.get("model_contributions", {}).keys()),
            })
        except Exception as error:
            detail = {
                "stage": "append_project_memory_retry",
                "error": type(error).__name__ + ": " + str(error),
            }
            post_processing_errors.append(detail)
            final_report["post_processing_errors"] = list(post_processing_errors)
            final_report["errors"].append({
                "model": "Coordinator",
                "stage": detail["stage"],
                "error": detail["error"],
            })
            try:
                report_file = save_report(final_report, task_id)
            except Exception as save_error:
                save_detail = {
                    "stage": "save_report_after_memory_retry",
                    "error": type(save_error).__name__ + ": " + str(save_error),
                }
                post_processing_errors.append(save_detail)
                final_report["post_processing_errors"] = list(post_processing_errors)
                final_report["errors"].append({
                    "model": "Coordinator",
                    "stage": save_detail["stage"],
                    "error": save_detail["error"],
                })

    record["status"] = status
    record["stage"] = stage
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
        "report_saved": str(report_file) if report_file else None,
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
