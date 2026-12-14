import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import workflow_runner
from core import report_builder


class WorkflowV07Tests(unittest.TestCase):
    def test_stage_one_isolated(self):
        prompt = workflow_runner.build_stage_prompt(
            "test task", 1, "ChatGPT", [], {"project_memory": {}}
        )
        self.assertIn('"previous_stage_results": []', prompt)

    def test_stage_failure_does_not_stop_other_models(self):
        calls = []
        def fake_call(model, prompt, stage, mode):
            calls.append(model)
            if model == "Gemini":
                raise RuntimeError("simulated provider failure")
            return {
                "model": model, "provider": model, "stage": stage,
                "mode": mode, "status": "simulated", "response": "mock"
            }
        with patch.object(workflow_runner, "call_model", side_effect=fake_call):
            results = workflow_runner.run_stage(
                "task", 1, [], {"project_memory": {}}
            )
        self.assertEqual(calls, ["ChatGPT", "Gemini", "Claude"])
        self.assertEqual(results[1]["status"], "error")
        self.assertEqual(results[2]["model"], "Claude")

    def test_mock_synthesis_is_not_fabricated(self):
        with patch.dict(os.environ, {"KIU_MODE": "mock"}, clear=False):
            with patch.dict(os.environ, {"KIU_ENABLE_SYNTHESIS": "true"}, clear=False):
                result = workflow_runner.run_synthesis("task", [], {})
        self.assertEqual(result["status"], "not_run_mock")
        self.assertNotIn("agreements", result)

    def test_live_synthesis_requires_explicit_enable_flag(self):
        with patch.dict(os.environ, {
            "KIU_MODE": "live",
            "KIU_ENABLE_SYNTHESIS": "false",
        }, clear=False):
            result = workflow_runner.run_synthesis("task", [], {})
        self.assertEqual(result["status"], "disabled")

    def test_valid_synthesis_is_parsed_but_unverified(self):
        payload = {
            "agreements": [], "disagreements": [], "evidence": [],
            "risks": [], "recommendations": [], "execution_steps": [],
            "unresolved_questions": [], "approval_required": True,
        }
        stages = [{
            "stage": 5,
            "name": "Final Report",
            "results": {
                "synthesis": {
                    "status": "success", "model": "ChatGPT", "mode": "live",
                    "response": json.dumps(payload),
                }
            },
        }]
        report = report_builder.build_report("task", stages)
        self.assertEqual(report["synthesis"]["status"], "validated")
        self.assertEqual(report["agreements"]["status"], "model_generated_unverified")
        self.assertFalse(report["approval"]["approved"])
        self.assertFalse(report["quality_control"]["evidence_externally_verified"])

    def test_invalid_synthesis_json_is_rejected(self):
        stages = [{
            "stage": 5, "name": "Final Report",
            "results": {"synthesis": {
                "status": "success", "mode": "live", "response": "not json"
            }},
        }]
        report = report_builder.build_report("task", stages)
        self.assertEqual(report["synthesis"]["status"], "invalid_json")
        self.assertEqual(report["agreements"]["items"], [])


if __name__ == "__main__":
    unittest.main()
