
import json
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent.parent


def collect_model_results(stages):
    collected = []

    for stage in stages:
        items = stage.get("results", [])

        if not isinstance(items, list):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue

            if "model" not in item:
                continue

            collected.append({
                "stage": stage.get("stage"),
                "stage_name": stage.get("name", "Unknown Stage"),
                "model": item["model"],
                "provider": item.get("provider", "unknown"),
                "response": item.get("response", ""),
                "mode": item.get("mode", "unknown"),
                "status": item.get("status", "unknown"),
                "timestamp": item.get("timestamp")
            })

    return collected


def collect_stage_status(stages):
    stage_status = []

    for stage in stages:
        items = stage.get("results", [])

        if isinstance(items, list):
            model_calls = [
                item for item in items
                if isinstance(item, dict) and "model" in item
            ]

            successful = sum(
                1 for item in model_calls
                if item.get("status") in ["success", "simulated"]
            )

            failed = sum(
                1 for item in model_calls
                if item.get("status") == "error"
            )

            stage_status.append({
                "stage": stage.get("stage"),
                "name": stage.get("name", "Unknown Stage"),
                "type": "model_stage",
                "model_calls": len(model_calls),
                "successful_calls": successful,
                "failed_calls": failed,
                "status": (
                    "completed" if failed == 0
                    else "completed_with_errors"
                )
            })

        else:
            stage_status.append({
                "stage": stage.get("stage"),
                "name": stage.get("name", "Unknown Stage"),
                "type": "coordinator_stage",
                "status": "report_generated"
            })

    return stage_status


def organize_model_contributions(model_results):
    models = {}

    for item in model_results:
        name = item["model"]

        if name not in models:
            models[name] = []

        models[name].append({
            "stage": item["stage"],
            "stage_name": item["stage_name"],
            "response": item["response"],
            "mode": item["mode"],
            "status": item["status"],
            "timestamp": item["timestamp"]
        })

    return models


def detect_modes(model_results):
    modes = sorted({
        item["mode"]
        for item in model_results
        if item.get("mode") != "unknown"
    })

    if not modes:
        return ["unknown"]

    return modes


def extract_errors(model_results):
    errors = []

    for item in model_results:
        if item.get("status") == "error":
            errors.append({
                "model": item["model"],
                "stage": item["stage"],
                "error": item["response"]
            })

    return errors


def build_report(task, stages):
    model_results = collect_model_results(stages)

    models = organize_model_contributions(model_results)

    stage_status = collect_stage_status(stages)

    modes = detect_modes(model_results)

    errors = extract_errors(model_results)

    completed_stages = sum(
        1 for stage in stage_status
        if stage["status"] in [
            "completed",
            "report_generated"
        ]
    )

    report = {
        "report_version": "0.6.0",

        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "task": task,

        "mode": modes,

        "stages_completed": completed_stages,

        "stage_details": stage_status,

        "model_contributions": models,

        "agreements": {
            "status": "requires_semantic_review",
            "items": [],
            "note": (
                "No verified consensus has been extracted. "
                "Model responses must be reviewed before "
                "claiming agreement."
            )
        },

        "disagreements": {
            "status": "requires_semantic_review",
            "items": [],
            "note": (
                "Differences between model opinions have not "
                "yet been semantically classified."
            )
        },

        "evidence": {
            "status": "requires_verification",
            "items": [],
            "note": (
                "No external evidence verification has been "
                "performed by this report builder."
            )
        },

        "risks": {
            "status": "requires_semantic_review",
            "items": [],
            "note": (
                "Risks must be extracted from actual model "
                "responses and checked before being treated "
                "as verified."
            )
        },

        "recommendations": {
            "status": "awaiting_review",
            "items": []
        },

        "execution_steps": {
            "status": "awaiting_review",
            "items": []
        },

        "errors": errors,

        "approval": {
            "required": True,
            "status": "waiting_for_user",
            "approved": False
        },

        "quality_control": {
            "majority_vote_used_as_proof": False,
            "disagreements_preserved": True,
            "unverified_claims_marked": True,
            "automatic_user_approval": False
        },

        "notice": (
            "This report organizes model contributions and "
            "execution status. Consensus, disagreements, "
            "evidence, risks and recommendations are not "
            "automatically verified by this module."
        )
    }

    return report


def save_report(report):
    report_dir = BASE / "reports"
    report_dir.mkdir(exist_ok=True)

    report_file = report_dir / "final_report.json"

    report_file.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    return report_file


if __name__ == "__main__":
    print("KIU FINAL REPORT BUILDER v0.6")
    print("Module loaded successfully.")
    print("Model contribution collection: READY")
    print("Stage status tracking: READY")
    print("Error tracking: READY")
    print("Approval protection: READY")
    print("Evidence verification: NOT YET IMPLEMENTED")
