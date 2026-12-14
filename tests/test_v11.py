import json
import tempfile
import unittest
from pathlib import Path

from core.decision_memory import (
    list_decision_events,
    list_decisions,
    propose_decision,
    resolve_decision,
)


class DecisionAuditV11Tests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory_file = Path(self.temp_dir.name) / "project_history.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_proposal_and_resolution_are_audited(self):
        proposed = propose_decision(
            "Keep MOCK as default",
            actor="discord:owner-test",
            memory_file=self.memory_file,
        )
        resolve_decision(
            proposed["decision_id"],
            "rejected",
            "discord:owner-test",
            "Rejected for test isolation",
            self.memory_file,
        )
        events = list_decision_events(self.memory_file)
        self.assertEqual([event["event_type"] for event in events], ["proposed", "rejected"])
        self.assertEqual(events[0]["decision_id"], proposed["decision_id"])
        self.assertEqual(events[1]["actor"], "discord:owner-test")

    def test_audit_log_preserves_previous_events(self):
        first = propose_decision("First", actor="owner", memory_file=self.memory_file)
        second = propose_decision("Second", actor="owner", memory_file=self.memory_file)
        resolve_decision(first["decision_id"], "confirmed", "owner", memory_file=self.memory_file)
        events = list_decision_events(self.memory_file)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[-1]["event_type"], "confirmed")
        self.assertEqual(list_decisions(self.memory_file)[1]["decision_id"], second["decision_id"])

    def test_invalid_or_repeated_resolution_does_not_add_audit_event(self):
        item = propose_decision("One-time decision", actor="owner", memory_file=self.memory_file)
        resolve_decision(item["decision_id"], "rejected", "owner", memory_file=self.memory_file)
        before = list_decision_events(self.memory_file)
        with self.assertRaises(ValueError):
            resolve_decision(item["decision_id"], "confirmed", "owner", memory_file=self.memory_file)
        self.assertEqual(list_decision_events(self.memory_file), before)

    def test_audit_limit_returns_latest_events(self):
        for index in range(4):
            propose_decision("Decision " + str(index), actor="owner", memory_file=self.memory_file)
        events = list_decision_events(self.memory_file, limit=2)
        self.assertEqual(len(events), 2)
        self.assertTrue(events[0]["title"].endswith("2"))
        self.assertTrue(events[1]["title"].endswith("3"))


if __name__ == "__main__":
    unittest.main()
