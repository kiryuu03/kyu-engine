
import os
import json
from pathlib import Path
from datetime import datetime, timezone

try:
    from .ai_adapter import call_model
    from .workflow_engine import get_all_stages
except ImportError:
    from ai_adapter import call_model
    from workflow_engine import get_all_stages


BASE = Path(__file__).resolve().parent.parent
MEMORY_FILE = BASE / "memory" / "project_history.json"

MODE = os.getenv("KIU_MODE", "mock").strip().lower()

MODELS = ["ChatGPT", "Gemini", "Claude"]

STAGE_MODEL_RULES = {
    1: ["ChatGPT", "Gemini", "Claude"],
    2: ["ChatGPT", "Gemini", "Claude"],
    3: ["Claude"],
    4: ["ChatGPT", "Gemini", "Claude"]
}


def load_project_memory():
    if not MEMORY_FILE.exists():
        return {
            "warning": "Project memory file is missing."
        }

    with open(MEMORY_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def load_project_context():
    memory = load_project_memory()

    return {
        "project_memory": memory,
        "rule_001": (
            "Before every analysis or review, inspect all "
            "available relevant project history and confirmed decisions."
        ),
        "principles": [
            "Do not ignore confirmed decisions.",
            "Do not repeat rejected ideas without new evidence.",
            "Preserve disagreements.",
            "Majority agreement is not proof.",
            "Never pretend to access unavailable history.",
            "Important decisions require user approval."
        ]
    }


def serialize_context(data):
    return json.dumps(
        data,
        ensure_ascii=False,
        indent=2,
        default=str
    )


def build_stage_prompt(
    task,
    stage,
    model,
    previous_results,
    project_context
):
    common = {
        "original_task": task,
        "current_stage": stage,
        "assigned_model": model,
        "project_context": project_context,
        "previous_stage_results": previous_results
    }

    stage_instructions = {
        1: (
            "INDEPENDENT ANALYSIS.\n"
            "Analyze the task independently.\n"
            "Do not assume other models' opinions.\n"
            "Identify facts, assumptions, risks and alternatives.\n"
            "Give your own complete recommendation."
        ),

        2: (
            "CROSS REVIEW.\n"
            "Review all available independent analyses.\n"
            "Identify agreements, disagreements and weak reasoning.\n"
            "Challenge other models with evidence or reasoning.\n"
            "Every criticism must include an alternative solution.\n"
            "Do not simply agree with the majority."
        ),

        3: (
            "CLAUDE INDEPENDENT REVIEW.\n"
            "Act as an independent critical reviewer.\n"
            "Find logical errors, missing information and risks.\n"
            "Challenge all previous proposals.\n"
            "Provide a complete alternative plan.\n"
            "Do not criticize without proposing improvements."
        ),

        4: (
            "FINAL JOINT REVIEW.\n"
            "Review all previous analyses, cross reviews and "
            "Claude's independent review.\n"
            "Evaluate evidence, disagreements, risks and alternatives.\n"
            "Identify what is supported, uncertain or unresolved.\n"
            "Do not erase disagreements merely to create consensus.\n"
            "Do not treat majority agreement as proof.\n"
            "Recommend the strongest combined approach."
        )
    }

    return (
        "KIU EVOLUTION ENGINE\n"
        "RULE 001: PROJECT HISTORY REVIEW REQUIRED\n\n"
        "You must distinguish:\n"
        "[FACT] [PLAN] [INFERENCE] [ASSUMPTION] [UNVERIFIED]\n\n"
        + stage_instructions[stage]
        + "\n\nFULL CONTEXT:\n"
        + serialize_context(common)
    )


def run_stage(
    task,
    stage,
    previous_results,
    project_context
):
    model_names = STAGE_MODEL_RULES[stage]
    stage_results = []

    for model in model_names:
        prompt = build_stage_prompt(
            task,
            stage,
            model,
            previous_results,
            project_context
        )

        result = call_model(
            model,
            prompt,
            stage,
            MODE
        )

        result["timestamp"] = datetime.now(
            timezone.utc
        ).isoformat()

        stage_results.append(result)

    return stage_results


def compact_results(results):
    compact = []

    for stage in results:
        compact.append({
            "stage": stage["stage"],
            "name": stage["name"],
            "results": stage["results"]
        })

    return compact


def create_final_report(task, results):
    successful = []
    failed = []

    for stage in results:
        for item in stage["results"]:
            if item.get("status") in ["success", "simulated"]:
                successful.append(item["model"])
            else:
                failed.append({
                    "model": item["model"],
                    "stage": stage["stage"],
                    "error": item.get("response", "Unknown error")
                })

    return {
        "task": task,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": MODE.upper(),
        "stages_completed": len(results),
        "successful_model_calls": len(successful),
        "failed_model_calls": failed,
        "model_contributions": sorted(set(successful)),
        "approval_required": True,
        "approval_status": "waiting_for_user",
        "notice": (
            "MOCK responses are simulated."
            if MODE == "mock"
            else (
                "Each model independently received the shared "
                "Final Joint Review context. This is not a live "
                "simultaneous group conversation."
            )
        )
    }


def run_workflow(task):
    workflow = get_all_stages()
    project_context = load_project_context()

    results = []

    for stage_number in range(1, 5):
        stage_definition = workflow[stage_number - 1]

        previous = compact_results(results)

        stage_results = run_stage(
            task,
            stage_number,
            previous,
            project_context
        )

        results.append({
            "stage": stage_number,
            "name": stage_definition["name"],
            "results": stage_results
        })

    final_report = create_final_report(task, results)

    final_definition = workflow[4]

    results.append({
        "stage": 5,
        "name": final_definition["name"],
        "results": final_report
    })

    return results


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        sys.exit("请在命令后输入任务内容")

    task = " ".join(sys.argv[1:])

    output = run_workflow(task)

    report_dir = BASE / "reports"
    report_dir.mkdir(exist_ok=True)

    report_file = report_dir / "latest_workflow.json"

    report_file.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("KIU WORKFLOW RUNNER v0.5")
    print("Mode:", MODE.upper())
    print("Stages completed:", len(output))
    print("Report saved:", report_file)

    for stage in output:
        print(
            str(stage["stage"]) + ". "
            + stage["name"]
        )

    print("KIU WORKFLOW RUNNER COMPLETED")
