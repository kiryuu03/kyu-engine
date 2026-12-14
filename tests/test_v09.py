import json
import tempfile
import unittest
from pathlib import Path

from core.project_memory import append_task_record, load_project_memory


class ProjectMemoryV09Tests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory_file = Path(self.temp_dir.name) / "project_history.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_append_records_execution_without_approving_decisions(self):
        self.memory_file.write_text(json.dumps({
            "project": "Kiu Evolution Engine",
            "version": "0.8.0",
            "history": [],
            "confirmed_rules": [{"id": "RULE_001"}],
        }), encoding="utf-8")

        record = append_task_record({
            "task_id": "task-001",
            "task": "Test persistent history",
            "status": "completed",
            "mode": "mock",
            "report_version": "0.9.0",
            "report_path": "reports/final_report.json",
            "models": ["ChatGPT", "Gemini", "Claude"],
        }, self.memory_file)

        saved = json.loads(self.memory_file.read_text(encoding="utf-8"))
        self.assertEqual(len(saved["history"]), 1)
        self.assertEqual(record["task_id"], "task-001")
        self.assertEqual(record["approval_status"], "waiting_for_user")
        self.assertFalse(record["approved"])
        self.assertEqual(record["decisions_confirmed"], [])

    def test_loader_exposes_recent_task_history_and_metadata(self):
        history = [
            {"task_id": "task-" + str(i), "task": "Task " + str(i)}
            for i in range(5)
        ]
        self.memory_file.write_text(json.dumps({
            "project": "Kiu Evolution Engine",
            "history": history,
            "confirmed_rules": [],
        }), encoding="utf-8")

        loaded = load_project_memory(self.memory_file, history_limit=2)
        self.assertEqual([x["task_id"] for x in loaded["history"]], ["task-3", "task-4"])
        self.assertEqual(loaded["history_metadata"]["available_entries"], 5)
        self.assertEqual(loaded["history_metadata"]["older_entries_omitted"], 3)

    def test_loader_reports_corrupt_memory_without_crashing(self):
        self.memory_file.write_text("{not valid json", encoding="utf-8")
        loaded = load_project_memory(self.memory_file)
        self.assertFalse(loaded["memory_available"])
        self.assertEqual(loaded["history"], [])
        self.assertIn("error", loaded)

    def test_missing_memory_returns_safe_empty_structure(self):
        loaded = load_project_memory(self.memory_file)
        self.assertTrue(loaded["memory_available"])
        self.assertEqual(loaded["history"], [])
        self.assertEqual(loaded["history_metadata"]["available_entries"], 0)


if __name__ == "__main__":
    unittest.main()
