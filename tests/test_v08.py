import json
import os
import unittest
from unittest.mock import patch

from core import workflow_runner
from core import report_builder


def simulated_call(model, prompt, stage, mode):
    return {
        "model": model,
        "provider": model,
        "stage": stage,
        "mode": mode,
        "status": "simulated",
        "response": "simulated response for " + model,
    }


class WorkflowV08Tests(unittest.TestCase):
    def setUp(self):
        self.project_context = {"project_memory": {"confirmed_rules": []}}

    def test_stage_one_remains_isolated(self):
        prompt = workflow_runner.build_stage_prompt(
            "test", 1, "ChatGPT", [], self.project_context
        )
        self.assertIn('"previous_stage_results": []', prompt)
        self.assertIn('"peer_review_results": []', prompt)

    def test_cross_review_runs_two_rounds_for_all_models(self):
        with patch.dict(os.environ, {"KIU_MODE": "mock"}, clear=False):
            with patch.object(workflow_runner, "call_model", side_effect=simulated_call):
                results = workflow_runner.run_stage(
                    "test", 2, [{"stage": 1, "name": "Independent Analysis", "results": []}],
                    self.project_context,
                )
        self.assertEqual(len(results), 6)
        self.assertEqual([item["review_round"] for item in results], [1, 1, 1, 2, 2, 2])
        self.assertEqual(
            [item["review_phase"] for item in results],
            ["initial_cross_review"] * 3 + ["response_to_peer_reviews"] * 3,
        )

    def test_cross_review_second_round_receives_first_round_peer_reviews(self):
        captured = []

        def capture(model, prompt, stage, mode):
            captured.append((model, prompt))
            return simulated_call(model, prompt, stage, mode)

        with patch.dict(os.environ, {"KIU_MODE": "mock"}, clear=False):
            with patch.object(workflow_runner, "call_model", side_effect=capture):
                workflow_runner.run_stage(
                    "test", 2, [{"stage": 1, "name": "Independent Analysis", "results": []}],
                    self.project_context,
                )
        second_round_prompts = [prompt for _, prompt in captured[3:]]
        self.assertEqual(len(second_round_prompts), 3)
        for prompt in second_round_prompts:
            self.assertIn("ROUND 2 — RESPONSE TO PEER REVIEWS", prompt)
            self.assertIn('"review_phase": "initial_cross_review"', prompt)
            self.assertIn('"review_round": 1', prompt)

    def test_final_joint_review_runs_two_rounds(self):
        with patch.dict(os.environ, {"KIU_MODE": "mock"}, clear=False):
            with patch.object(workflow_runner, "call_model", side_effect=simulated_call):
                results = workflow_runner.run_stage(
                    "test", 4, [{"stage": 1, "name": "Earlier Work", "results": []}],
                    self.project_context,
                )
        self.assertEqual(len(results), 6)
        self.assertEqual([item["review_round"] for item in results], [1, 1, 1, 2, 2, 2])
        self.assertTrue(all(item["review_phase"] == "independent_final_review" for item in results[:3]))
        self.assertTrue(all(item["review_phase"] == "joint_reconciliation_review" for item in results[3:]))

    def test_one_provider_failure_does_not_stop_remaining_review_calls(self):
        calls = []

        def fail_gemini_once(model, prompt, stage, mode):
            calls.append(model)
            if model == "Gemini" and len(calls) == 2:
                raise RuntimeError("test failure")
            return simulated_call(model, prompt, stage, mode)

        with patch.dict(os.environ, {"KIU_MODE": "mock"}, clear=False):
            with patch.object(workflow_runner, "call_model", side_effect=fail_gemini_once):
                results = workflow_runner.run_stage(
                    "test", 2, [], self.project_context
                )
        self.assertEqual(len(calls), 6)
        self.assertEqual(len(results), 6)
        self.assertEqual(results[1]["status"], "error")
        self.assertEqual(results[2]["model"], "Claude")
        self.assertEqual(results[3]["review_round"], 2)

    def test_report_records_round_metadata_and_model_contributions(self):
        stages = [{
            "stage": 2,
            "name": "Cross Review",
            "review_rounds": [
                {"round": 1, "name": "Initial Cross Review", "model_calls": 3,
                 "successful_calls": 3, "failed_calls": 0},
                {"round": 2, "name": "Response to Peer Reviews", "model_calls": 3,
                 "successful_calls": 3, "failed_calls": 0},
            ],
            "results": [
                {
                    "model": model, "provider": model, "stage": 2,
                    "mode": "mock", "status": "simulated", "response": "test",
                    "review_round": round_number, "review_phase": phase,
                }
                for round_number, phase in [
                    (1, "initial_cross_review"),
                    (2, "response_to_peer_reviews"),
                ]
                for model in ["ChatGPT", "Gemini", "Claude"]
            ],
        }, {
            "stage": 5,
            "name": "Final Report",
            "results": {"synthesis": {"status": "not_run_mock", "mode": "mock"}},
        }]
        report = report_builder.build_report("test", stages)
        self.assertEqual(report["report_version"], report_builder.REPORT_VERSION)
        self.assertEqual(len(report["review_protocol"]), 1)
        self.assertEqual(report["review_protocol"][0]["rounds"][1]["round"], 2)
        self.assertEqual(len(report["model_contributions"]["ChatGPT"]), 2)
        self.assertEqual(report["model_contributions"]["ChatGPT"][1]["review_round"], 2)
        self.assertTrue(report["quality_control"]["review_rounds_are_sequential_not_simultaneous"])

    def test_mock_synthesis_stays_disabled_and_unfabricated(self):
        with patch.dict(os.environ, {
            "KIU_MODE": "mock",
            "KIU_ENABLE_SYNTHESIS": "true",
        }, clear=False):
            result = workflow_runner.run_synthesis("test", [], self.project_context)
        self.assertEqual(result["status"], "not_run_mock")
        self.assertNotIn("agreements", result)


if __name__ == "__main__":
    unittest.main()
