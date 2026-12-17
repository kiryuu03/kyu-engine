import json
import tempfile
import unittest
from pathlib import Path

from core.decision_memory import list_decisions, propose_decision, resolve_decision
from core import report_builder
from core.project_memory import initialize_project_memory


class DecisionMemoryV10Tests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory_file = Path(self.temp_dir.name) / "project_history.json"
        initialize_project_memory(self.memory_file)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_proposal_does_not_create_a_missing_memory_file(self):
        missing_file = Path(self.temp_dir.name) / "missing_memory.json"
        with self.assertRaises(FileNotFoundError):
            propose_decision("Must not recreate missing memory", memory_file=missing_file)
        self.assertFalse(missing_file.exists())

    def test_proposal_is_pending_and_not_approved(self):
        item = propose_decision("Use Discord as the user interface", memory_file=self.memory_file)
        saved = json.loads(self.memory_file.read_text(encoding="utf-8"))
        self.assertEqual(item["status"], "pending")
        self.assertFalse(item["approved"])
        self.assertEqual(saved["decisions"][0]["decision_id"], item["decision_id"])

    def test_explicit_confirmation_records_actor(self):
        item = propose_decision("Enable feature X", memory_file=self.memory_file)
        resolved = resolve_decision(item["decision_id"], "confirmed", "discord:owner-1", "Approved by owner", self.memory_file)
        self.assertEqual(resolved["status"], "confirmed")
        self.assertTrue(resolved["approved"])
        self.assertEqual(resolved["actor"], "discord:owner-1")

    def test_rejection_never_marks_approved(self):
        item = propose_decision("Change workflow", memory_file=self.memory_file)
        resolved = resolve_decision(item["decision_id"], "rejected", "discord:owner-1", memory_file=self.memory_file)
        self.assertEqual(resolved["status"], "rejected")
        self.assertFalse(resolved["approved"])

    def test_resolution_requires_explicit_actor_and_valid_status(self):
        item = propose_decision("Decision", memory_file=self.memory_file)
        with self.assertRaises(ValueError):
            resolve_decision(item["decision_id"], "confirmed", "", memory_file=self.memory_file)
        with self.assertRaises(ValueError):
            resolve_decision(item["decision_id"], "pending", "owner", memory_file=self.memory_file)

    def test_only_pending_decisions_can_be_resolved_once(self):
        item = propose_decision("Decision", memory_file=self.memory_file)
        resolve_decision(item["decision_id"], "confirmed", "owner", memory_file=self.memory_file)
        with self.assertRaises(ValueError):
            resolve_decision(item["decision_id"], "rejected", "owner", memory_file=self.memory_file)

    def test_list_can_filter_status(self):
        propose_decision("A", memory_file=self.memory_file)
        self.assertEqual(len(list_decisions(self.memory_file, status="pending")), 1)
        self.assertEqual(list_decisions(self.memory_file, status="confirmed"), [])


    def test_loaded_memory_reports_decision_counts(self):
        from core.project_memory import load_project_memory
        propose_decision("Pending item", memory_file=self.memory_file)
        item = propose_decision("Confirmed item", memory_file=self.memory_file)
        resolve_decision(item["decision_id"], "confirmed", "owner", memory_file=self.memory_file)
        loaded = load_project_memory(self.memory_file)
        self.assertEqual(loaded["decision_metadata"]["available_entries"], 2)
        self.assertEqual(loaded["decision_metadata"]["pending"], 1)
        self.assertEqual(loaded["decision_metadata"]["confirmed"], 1)

    def test_report_exposes_memory_state_without_approving_anything(self):
        from core.report_builder import build_report
        memory = {
            "memory_available": True,
            "history_metadata": {"available_entries": 4, "included_entries": 4},
            "decision_metadata": {"available_entries": 2, "pending": 1, "confirmed": 1, "rejected": 0},
        }
        report = build_report("test", [], project_memory=memory)
        self.assertEqual(report["report_version"], report_builder.REPORT_VERSION)
        self.assertEqual(report["project_memory"]["decisions"]["pending"], 1)
        self.assertFalse(report["approval"]["approved"])


if __name__ == "__main__":
    unittest.main()
