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
REVIEW_ROUND_NAMES = {
    2: ["Initial Cross Review", "Response to Peer Reviews"],
    4: ["Independent Final Review", "Joint Reconciliation Review"],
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


def build_stage_prompt(
    task,
    stage,
    model,
    previous_results,
    project_context,
    review_round=1,
    review_phase=None,
    peer_review_results=None,
):
    peer_review_results = peer_review_results or []
    common = {
        "original_task": task,
        "current_stage": stage,
        "assigned_model": model,
        "project_context": project_context,
        "previous_stage_results": previous_results,
        "review_round": review_round,
        "review_phase": review_phase,
        "peer_review_results": peer_review_results,
    }

    instructions = {
        1: (
            "INDEPENDENT ANALYSIS. Analyze independently without seeing "
            "other models' answers. Identify facts, assumptions, risks, "
            "alternatives and a complete recommendation."
        ),
        2: (
            "CROSS REVIEW. Review the other models' Stage 1 analyses. "
            "Identify agreements, disagreements and weak reasoning. "
            "Every criticism must include a practical alternative. "
            "Do not treat majority agreement as proof."
        ),
        3: (
            "CLAUDE INDEPENDENT REVIEW. Independently find logical errors, "
            "missing information and risks. Challenge prior proposals and "
            "provide a complete alternative plan, not criticism alone."
        ),
        4: (
            "FINAL JOINT REVIEW. Evaluate the shared record from Stages 1-3, "
            "including both Cross Review rounds and Claude's independent "
            "review. Assess evidence, disagreements, risks and alternatives. "
            "State what is supported, uncertain and unresolved."
        ),
    }

    if stage == 2 and review_round == 1:
        round_instruction = (
            "ROUND 1 — INITIAL CROSS REVIEW. Independently review the Stage 1 "
            "analyses from the other models. Explicitly name the model whose "
            "claim you are reviewing. Do not claim to have seen other Stage 2 "
            "reviews in this round."
        )
    elif stage == 2 and review_round == 2:
        round_instruction = (
            "ROUND 2 — RESPONSE TO PEER REVIEWS. You are now given every "
            "available Round 1 Cross Review. Respond directly to critiques "
            "of your own analysis, assess the other reviews, correct errors, "
            "and offer practical alternatives. Preserve unresolved disputes. "
            "Do not treat agreement by multiple models as proof."
        )
    elif stage == 4 and review_round == 1:
        round_instruction = (
            "ROUND 1 — INDEPENDENT FINAL REVIEW. Each model independently "
            "reviews the same Stage 1-3 record. Do not assume other models' "
            "Stage 4 opinions are visible in this round."
        )
    elif stage == 4 and review_round == 2:
        round_instruction = (
            "ROUND 2 — JOINT RECONCILIATION REVIEW. Review all available "
            "Round 1 Final Review opinions. Respond to specific positions, "
            "identify which disagreements can be resolved by evidence, and "
            "which remain unresolved. Do not erase minority positions or use "
            "majority vote as proof."
        )
    else:
        round_instruction = ""

    prompt_parts = [
        "KIU EVOLUTION ENGINE",
        "RULE 001: PROJECT HISTORY REVIEW REQUIRED",
        "Label claims [FACT], [PLAN], [INFERENCE], [ASSUMPTION] or [UNVERIFIED].",
        instructions[stage],
    ]
    if round_instruction:
        prompt_parts.append(round_instruction)
    prompt_parts.extend([
        "FULL CONTEXT:",
        serialize_context(common),
    ])
    return "\n\n".join(prompt_parts)


def _error_result(model, stage, mode, error, review_round=1, review_phase=None):
    providers = {"ChatGPT": "OpenAI", "Gemini": "Google", "Claude": "Anthropic"}
    return {
        "model": model,
        "provider": providers.get(model, "unknown"),
        "stage": stage,
        "mode": mode,
        "status": "error",
        "response": type(error).__name__ + ": " + str(error),
        "review_round": review_round,
        "review_phase": review_phase,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def _run_model_round(
    task,
    stage,
    models,
    previous_results,
    project_context,
    review_round=1,
    review_phase=None,
    peer_review_results=None,
):
    mode = current_mode()
    stage_results = []
    for model in models:
        prompt = build_stage_prompt(
            task,
            stage,
            model,
            previous_results,
            project_context,
            review_round=review_round,
            review_phase=review_phase,
            peer_review_results=peer_review_results,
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
            result["review_round"] = review_round
            result["review_phase"] = review_phase
            result["timestamp"] = datetime.now(timezone.utc).isoformat()
        except Exception as error:
            result = _error_result(
                model, stage, mode, error, review_round, review_phase
            )
        stage_results.append(result)
    return stage_results


def run_stage(task, stage, previous_results, project_context):
    models = STAGE_MODEL_RULES[stage]

    if stage not in REVIEW_ROUND_NAMES:
        phase = "independent_analysis" if stage == 1 else "claude_independent_review"
        return _run_model_round(
            task, stage, models, previous_results, project_context,
            review_round=1, review_phase=phase,
        )

    if stage == 2:
        first_phase = "initial_cross_review"
        second_phase = "response_to_peer_reviews"
    else:
        first_phase = "independent_final_review"
        second_phase = "joint_reconciliation_review"

    first_round = _run_model_round(
        task, stage, models, previous_results, project_context,
        review_round=1, review_phase=first_phase,
    )

    first_round_record = {
        "stage": stage,
        "name": REVIEW_ROUND_NAMES[stage][0],
        "results": first_round,
    }
    second_context = list(previous_results) + [first_round_record]

    second_round = _run_model_round(
        task, stage, models, second_context, project_context,
        review_round=2,
        review_phase=second_phase,
        peer_review_results=first_round,
    )
    return first_round + second_round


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
        "Synthesize the actual model responses supplied below, including "
        "both rounds of Stages 2 and 4. Do not invent agreement, evidence, "
        "citations, tests, or facts. Keep disagreements visible. Majority "
        "agreement is not proof. Mark unsupported claims unverified and use "
        "source='unavailable' when no source was supplied. Recommendations "
        "must include rationale and caveats. Do not imply the user approved "
        "anything. Return ONLY valid JSON matching this schema, with every "
        "top-level key present and arrays when empty: "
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
                "Stages 2 and 4 use two sequential review rounds, not a "
                "simultaneous live group chat. Stage 5 synthesis is a separate "
                "OpenAI call when explicitly enabled."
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
        review_rounds = []
        if stage_number in REVIEW_ROUND_NAMES:
            for round_number, round_name in enumerate(
                REVIEW_ROUND_NAMES[stage_number], start=1
            ):
                round_calls = [
                    item for item in stage_results
                    if item.get("review_round") == round_number
                ]
                review_rounds.append({
                    "round": round_number,
                    "name": round_name,
                    "model_calls": len(round_calls),
                    "successful_calls": sum(
                        1 for item in round_calls
                        if item.get("status") in ("success", "simulated")
                    ),
                    "failed_calls": sum(
                        1 for item in round_calls if item.get("status") == "error"
                    ),
                })
        stage_record = {
            "stage": stage_number,
            "name": stage_definition["name"],
            "results": stage_results,
        }
        if review_rounds:
            stage_record["review_rounds"] = review_rounds
        results.append(stage_record)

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
    print("KIU WORKFLOW RUNNER v0.8")
    print("Mode:", current_mode().upper())
    print("Stages completed:", len(output))
    print("Stage 5 synthesis:", output[-1]["results"].get("synthesis", {}).get("status"))
    for stage in output:
        print(str(stage["stage"]) + ". " + stage["name"])
        for round_info in stage.get("review_rounds", []):
            print(
                "   Round " + str(round_info["round"]) + ": "
                + round_info["name"] + " — "
                + str(round_info["successful_calls"]) + "/"
                + str(round_info["model_calls"]) + " successful"
            )
    print("Report saved:", report_file)
    print("KIU WORKFLOW RUNNER COMPLETED")
