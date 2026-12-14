import json
import os
from datetime import datetime, timezone
from pathlib import Path

try:
    from .ai_adapter import call_model
    from .workflow_engine import get_all_stages
except ImportError:
    from ai_adapter import call_model
    from workflow_engine import get_all_stages

BASE = Path(__file__).resolve().parent.parent
MEMORY_FILE = BASE / "memory" / "project_history.json"
MODELS = ["ChatGPT", "Gemini", "Claude"]
STAGE_MODEL_RULES = {
    1: ["ChatGPT", "Gemini", "Claude"],
    2: ["ChatGPT", "Gemini", "Claude"],
    3: ["Claude"],
    4: ["ChatGPT", "Gemini", "Claude"],
}


def current_mode():
    return os.getenv("KIU_MODE", "mock").strip().lower()


def load_project_memory():
    if not MEMORY_FILE.exists():
        return {"warning": "Project memory file is missing."}
    try:
        return json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as error:
        return {
            "warning": "Project memory could not be loaded.",
            "error": type(error).__name__,
        }


def load_project_context():
    return {
        "project_memory": load_project_memory(),
        "rule_001": (
            "Before every analysis or review, inspect all available "
            "relevant project history and confirmed decisions."
        ),
        "principles": [
            "Do not ignore confirmed decisions.",
            "Do not repeat rejected ideas without new evidence.",
            "Preserve disagreements.",
            "Majority agreement is not proof.",
            "Never pretend to access unavailable history.",
            "Important decisions require user approval.",
            "Separate facts, plans, inferences, assumptions and unverified claims.",
        ],
    }


def serialize_context(data):
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def build_stage_prompt(task, stage, model, previous_results, project_context):
    common = {
        "original_task": task,
        "current_stage": stage,
        "assigned_model": model,
        "project_context": project_context,
        # Stage 1 is deliberately isolated: this list is empty.
        "previous_stage_results": previous_results,
    }
    instructions = {
        1: (
            "INDEPENDENT ANALYSIS. Analyze independently without seeing "
            "other models' answers. Identify facts, assumptions, risks, "
            "alternatives and a complete recommendation."
        ),
        2: (
            "CROSS REVIEW. Review the other models' Stage 1 analyses and "
            "the available record. Identify agreements, disagreements and "
            "weak reasoning. Every criticism must include a practical "
            "alternative. Do not treat majority agreement as proof."
        ),
        3: (
            "CLAUDE INDEPENDENT REVIEW. Independently find logical errors, "
            "missing information and risks. Challenge prior proposals and "
            "provide a complete alternative plan, not criticism alone."
        ),
        4: (
            "FINAL JOINT REVIEW ROUND. Independently review the same shared "
            "record of prior analyses, cross-reviews and Claude's review. "
            "Evaluate evidence, disagreements, risks and alternatives. "
            "State what is supported, uncertain and unresolved. Preserve "
            "disagreements; majority agreement is not proof. This is a "
            "parallel review round, not a live simultaneous group chat."
        ),
    }
    return (
        "KIU EVOLUTION ENGINE\n"
        "RULE 001: PROJECT HISTORY REVIEW REQUIRED\n"
        "Label claims [FACT], [PLAN], [INFERENCE], [ASSUMPTION] or [UNVERIFIED].\n\n"
        + instructions[stage]
        + "\n\nFULL CONTEXT:\n"
        + serialize_context(common)
    )


def _error_result(model, stage, mode, error):
    providers = {"ChatGPT": "OpenAI", "Gemini": "Google", "Claude": "Anthropic"}
    return {
        "model": model,
        "provider": providers.get(model, "unknown"),
        "stage": stage,
        "mode": mode,
        "status": "error",
        "response": type(error).__name__ + ": " + str(error),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def run_stage(task, stage, previous_results, project_context):
    mode = current_mode()
    stage_results = []
    for model in STAGE_MODEL_RULES[stage]:
        prompt = build_stage_prompt(
            task, stage, model, previous_results, project_context
        )
        try:
            result = call_model(model, prompt, stage, mode)
            if not isinstance(result, dict):
                raise TypeError("Model adapter returned a non-dictionary result.")
            result = dict(result)
            result.setdefault("model", model)
            result.setdefault("stage", stage)
            result.setdefault("mode", mode)
            result.setdefault("status", "unknown")
            result.setdefault("response", "")
            result["timestamp"] = datetime.now(timezone.utc).isoformat()
        except Exception as error:
            # One provider failure must not prevent the remaining models from running.
            result = _error_result(model, stage, mode, error)
        stage_results.append(result)
    return stage_results


def compact_results(results):
    return [
        {
            "stage": stage["stage"],
            "name": stage["name"],
            "results": stage["results"],
        }
        for stage in results
    ]


def build_synthesis_prompt(task, previous_results, project_context):
    output_contract = {
        "agreements": [{"claim": "string", "supporting_models": ["string"], "confidence": "high|medium|low"}],
        "disagreements": [{"topic": "string", "positions": [{"model": "string", "position": "string"}], "why_unresolved": "string"}],
        "evidence": [{"claim": "string", "source": "string or unavailable", "verification_status": "verified|unverified|not_provided"}],
        "risks": [{"risk": "string", "severity": "high|medium|low", "mitigation": "string"}],
        "recommendations": [{"recommendation": "string", "rationale": "string", "support": ["string"], "caveats": ["string"]}],
        "execution_steps": [{"step": 1, "action": "string", "owner": "string", "dependency": "string or none"}],
        "unresolved_questions": ["string"],
        "approval_required": True
    }
    context = {
        "task": task,
        "project_context": project_context,
        "stage_1_to_4_results": previous_results,
    }
    return (
        "You are the Stage 5 Coordinator for Kiu Evolution Engine. "
        "Synthesize the actual model responses supplied below. Do not invent "
        "agreement, evidence, citations, tests, or facts. Keep disagreements "
        "visible. Majority agreement is not proof. Mark unsupported claims "
        "unverified and use source='unavailable' when no source was supplied. "
        "Recommendations must include rationale and caveats. Do not imply "
        "the user approved anything. Return ONLY valid JSON matching this "
        "schema, with every top-level key present and arrays when empty: "
        + json.dumps(output_contract, ensure_ascii=False)
        + "\n\nINPUT:\n"
        + serialize_context(context)
    )


def run_synthesis(task, previous_results, project_context):
    mode = current_mode()
    enabled = os.getenv("KIU_ENABLE_SYNTHESIS", "").strip().lower() == "true"
    if mode != "live":
        return {
            "status": "not_run_mock",
            "mode": mode,
            "enabled": enabled,
            "message": (
                "MOCK mode does not perform semantic synthesis. "
                "No consensus, evidence, risks or recommendations were fabricated."
            ),
        }
    if not enabled:
        return {
            "status": "disabled",
            "mode": mode,
            "enabled": False,
            "message": (
                "Stage 5 synthesis is disabled. Set KIU_ENABLE_SYNTHESIS=true "
                "only after explicitly authorizing the additional OpenAI API call."
            ),
        }
    prompt = build_synthesis_prompt(task, previous_results, project_context)
    try:
        result = call_model("ChatGPT", prompt, 5, mode)
        result = dict(result)
        result["timestamp"] = datetime.now(timezone.utc).isoformat()
        result["purpose"] = "stage_5_semantic_synthesis"
        return result
    except Exception as error:
        return _error_result("ChatGPT", 5, mode, error)


def create_final_report(task, results, synthesis):
    calls = [
        item
        for stage in results
        for item in stage["results"]
        if isinstance(stage.get("results"), list) and isinstance(item, dict)
    ]
    successful = [
        item.get("model") for item in calls
        if item.get("status") in ("success", "simulated")
    ]
    failed = [
        {
            "model": item.get("model", "unknown"),
            "stage": item.get("stage"),
            "error": item.get("response", "Unknown error"),
        }
        for item in calls if item.get("status") == "error"
    ]
    return {
        "task": task,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": current_mode().upper(),
        "stages_completed": len(results) + 1,
        "successful_model_calls": len(successful),
        "failed_model_calls": failed,
        "model_contributions": sorted(set(successful)),
        "synthesis": synthesis,
        "approval_required": True,
        "approval_status": "waiting_for_user",
        "notice": (
            "MOCK responses are simulated; Stage 5 semantic synthesis was not run."
            if current_mode() == "mock"
            else (
                "Stage 4 consists of independent reviews of the same prior record, "
                "not a simultaneous group conversation. Stage 5 synthesis is "
                "a separate OpenAI call when explicitly enabled."
            )
        ),
    }


def run_workflow(task):
    workflow = get_all_stages()
    project_context = load_project_context()
    results = []

    for stage_number in range(1, 5):
        stage_definition = workflow[stage_number - 1]
        previous = compact_results(results)
        stage_results = run_stage(
            task, stage_number, previous, project_context
        )
        results.append({
            "stage": stage_number,
            "name": stage_definition["name"],
            "results": stage_results,
        })

    prior_context = compact_results(results)
    synthesis = run_synthesis(task, prior_context, project_context)
    final_report = create_final_report(task, results, synthesis)
    final_definition = workflow[4]
    results.append({
        "stage": 5,
        "name": final_definition["name"],
        "results": final_report,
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
        encoding="utf-8",
    )
    print("KIU WORKFLOW RUNNER v0.7")
    print("Mode:", current_mode().upper())
    print("Stages completed:", len(output))
    print("Stage 5 synthesis:", output[-1]["results"].get("synthesis", {}).get("status"))
    print("Report saved:", report_file)
    for stage in output:
        print(str(stage["stage"]) + ". " + stage["name"])
    print("KIU WORKFLOW RUNNER COMPLETED")
