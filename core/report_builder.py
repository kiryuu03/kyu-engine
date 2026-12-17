import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REPORT_VERSION = "1.1.1"
SYNTHESIS_ARRAY_FIELDS = (
    "agreements", "disagreements", "evidence", "risks",
    "recommendations", "execution_steps", "unresolved_questions",
)


def _model_items(stage):
    items = stage.get("results", [])
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict) and "model" in item]
    if isinstance(items, dict) and "model" in items:
        return [items]
    return []


def collect_model_results(stages):
    collected = []
    for stage in stages:
        for item in _model_items(stage):
            collected.append({
                "stage": stage.get("stage"),
                "stage_name": stage.get("name", "Unknown Stage"),
                "model": item["model"],
                "provider": item.get("provider", "unknown"),
                "response": item.get("response", ""),
                "mode": item.get("mode", "unknown"),
                "status": item.get("status", "unknown"),
                "review_round": item.get("review_round"),
                "review_phase": item.get("review_phase"),
                "timestamp": item.get("timestamp"),
            })
    return collected


def collect_stage_status(stages):
    output = []
    for stage in stages:
        items = _model_items(stage)
        raw_results = stage.get("results", [])
        if items:
            successful = sum(1 for item in items if item.get("status") == "success")
            simulated = sum(1 for item in items if item.get("status") == "simulated")
            failed = sum(1 for item in items if item.get("status") == "error")
            if failed:
                stage_result_status = "completed_with_errors"
            elif simulated and successful:
                stage_result_status = "completed_with_simulation"
            elif simulated:
                stage_result_status = "simulated"
            else:
                stage_result_status = "completed"
            item = {
                "stage": stage.get("stage"),
                "name": stage.get("name", "Unknown Stage"),
                "type": "model_stage",
                "model_calls": len(items),
                "successful_calls": successful,
                "simulated_calls": simulated,
                "failed_calls": failed,
                "status": stage_result_status,
            }
            if stage.get("review_rounds"):
                item["review_rounds"] = stage["review_rounds"]
            output.append(item)
        elif isinstance(raw_results, dict) and raw_results.get("synthesis"):
            output.append({
                "stage": stage.get("stage"),
                "name": stage.get("name", "Final Report"),
                "type": "coordinator_synthesis",
                "status": raw_results["synthesis"].get("status", "unknown"),
            })
        else:
            output.append({
                "stage": stage.get("stage"),
                "name": stage.get("name", "Unknown Stage"),
                "type": "coordinator_stage",
                "status": "report_generated",
            })
    return output


def organize_model_contributions(model_results):
    models = {}
    for item in model_results:
        models.setdefault(item["model"], []).append({
            "stage": item["stage"],
            "stage_name": item["stage_name"],
            "response": item["response"],
            "mode": item["mode"],
            "status": item["status"],
            "review_round": item["review_round"],
            "review_phase": item["review_phase"],
            "timestamp": item["timestamp"],
        })
    return models


def detect_modes(model_results):
    modes = sorted({
        item.get("mode", "unknown")
        for item in model_results
        if item.get("mode") not in (None, "unknown")
    })
    if not modes:
        return "unknown"
    return modes[0] if len(modes) == 1 else "mixed"


def extract_errors(model_results):
    return [
        {
            "model": item["model"],
            "stage": item["stage"],
            "review_round": item.get("review_round"),
            "error": item["response"],
        }
        for item in model_results if item.get("status") == "error"
    ]


def _parse_synthesis(stages):
    for stage in reversed(stages):
        payload = stage.get("results")
        if not isinstance(payload, dict) or not isinstance(payload.get("synthesis"), dict):
            continue
        synthesis = payload["synthesis"]
        status = synthesis.get("status", "unknown")
        result = {
            "status": status,
            "model": synthesis.get("model", "ChatGPT"),
            "mode": synthesis.get("mode", "unknown"),
            "enabled": synthesis.get("enabled"),
            "message": synthesis.get("message"),
            "timestamp": synthesis.get("timestamp"),
            "content": None,
            "raw_response": synthesis.get("response"),
            "validation_errors": [],
        }
        if status != "success":
            return result
        raw = synthesis.get("response", "")
        try:
            if not isinstance(raw, str):
                raise ValueError("Synthesis response is not text.")
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3].strip()
                if cleaned.lower().startswith("json"):
                    cleaned = cleaned[4:].strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValueError("Top-level synthesis JSON must be an object.")
            for field in SYNTHESIS_ARRAY_FIELDS:
                if field not in parsed or not isinstance(parsed[field], list):
                    result["validation_errors"].append("Missing or non-array field: " + field)
            if parsed.get("approval_required") is not True:
                result["validation_errors"].append("approval_required must be true.")
            if result["validation_errors"]:
                result["status"] = "invalid_structure"
            else:
                result["content"] = parsed
                result["status"] = "validated"
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            result["status"] = "invalid_json"
            result["validation_errors"].append(type(error).__name__ + ": " + str(error))
        return result
    return {
        "status": "missing",
        "content": None,
        "raw_response": None,
        "validation_errors": [],
        "message": "No Stage 5 synthesis payload was found.",
    }


def build_report(task, stages, project_memory=None):
    model_results = collect_model_results(stages)
    synthesis = _parse_synthesis(stages)
    semantic = synthesis.get("content") if synthesis.get("status") == "validated" else None
    modes = detect_modes(model_results)
    stage_status = collect_stage_status(stages)
    model_stage_details = [item for item in stage_status if item.get("type") == "model_stage"]
    model_stages_total = len(model_stage_details)
    model_stages_completed = sum(1 for item in model_stage_details if item.get("status") == "completed")
    model_stages_simulated = sum(1 for item in model_stage_details if item.get("status") == "simulated")
    model_stages_with_simulation = sum(
        1 for item in model_stage_details
        if item.get("status") == "completed_with_simulation"
    )

    def semantic_section(key, unavailable_status, note):
        if semantic is not None:
            return {"status": "model_generated_unverified", "items": semantic[key]}
        return {"status": unavailable_status, "items": [], "note": note}

    review_protocol = []
    for stage in stages:
        rounds = stage.get("review_rounds")
        if rounds:
            review_protocol.append({
                "stage": stage.get("stage"),
                "name": stage.get("name"),
                "rounds": rounds,
            })

    memory = project_memory if isinstance(project_memory, dict) else {}
    report = {
        "report_version": REPORT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "task": task,
        "mode": modes,
        "stages_completed": model_stages_completed,
        "model_stages_completed": model_stages_completed,
        "model_stages_total": model_stages_total,
        "model_stages_simulated": model_stages_simulated,
        "model_stages_with_simulation": model_stages_with_simulation,
        "final_report_generated": True,
        "semantic_synthesis_status": synthesis.get("status", "unknown"),
        "stage_details": stage_status,
        "review_protocol": review_protocol,
        "project_memory": {
            "available": memory.get("memory_available", False),
            "execution_history": memory.get("history_metadata", {}),
            "decisions": memory.get("decision_metadata", {}),
            "warning": memory.get("warning"),
        },
        "model_contributions": organize_model_contributions(model_results),
        "synthesis": synthesis,
        "agreements": semantic_section("agreements", "not_generated", "No semantic synthesis was generated; no agreement is inferred."),
        "disagreements": semantic_section("disagreements", "not_generated", "No semantic synthesis was generated; disagreements are not erased."),
        "evidence": semantic_section("evidence", "not_verified", "No external evidence verification was performed by this report builder."),
        "risks": semantic_section("risks", "not_generated", "No semantic risk extraction was performed."),
        "recommendations": semantic_section("recommendations", "not_generated", "No semantic recommendations were generated."),
        "execution_steps": semantic_section("execution_steps", "not_generated", "No semantic execution plan was generated."),
        "unresolved_questions": semantic.get("unresolved_questions", []) if semantic is not None else [],
        "errors": extract_errors(model_results),
        "approval": {"required": True, "status": "waiting_for_user", "approved": False},
        "quality_control": {
            "policy": [
                "Majority vote is not treated as proof.",
                "Disagreements must be preserved rather than erased.",
                "Unverified claims must be marked.",
                "External evidence verification is not performed by this report builder.",
                "User approval is never automatic.",
                "Semantic content requires human review.",
                "Review rounds are sequential, not simultaneous.",
                "Decision ledger changes require explicit user action.",
            ],
            "automatic_user_approval": False,
            "review_rounds_are_sequential_not_simultaneous": True,
            "evidence_externally_verified": False,
        },
        "notice": (
            "Validated Stage 5 JSON means structurally valid model-generated content only. "
            "It does not independently verify facts, evidence, citations or recommendations. "
            "Stages 2 and 4 use two sequential review rounds, not a simultaneous live group "
            "conversation. Decision proposals remain pending until an explicit owner action. "
            "User approval remains required."
        ),
    }
    return report


def save_report(report, task_id):
    """Save one report per task using an atomic replacement."""
    task_token = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(task_id)).strip("._-")
    if not task_token:
        raise ValueError("A non-empty task_id is required to save a report.")
    report_dir = BASE / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_file = report_dir / ("final_report_" + task_token + ".json")
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    fd, temporary_name = tempfile.mkstemp(
        prefix="." + report_file.name + ".",
        suffix=".tmp",
        dir=str(report_dir),
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, report_file)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return report_file


if __name__ == "__main__":
    print("KIU FINAL REPORT BUILDER v1.0")
    print("Module loaded successfully.")
    print("Structured synthesis parsing: READY")
    print("Two-round peer review tracking: READY")
    print("Persistent project and decision memory: READY")
    print("Evidence verification boundary: EXPLICIT")
    print("User approval protection: READY")
