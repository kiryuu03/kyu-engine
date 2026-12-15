import json
import multiprocessing
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.decision_memory import (
    list_decision_events,
    list_decisions,
    propose_decision,
    resolve_decision,
)
from core.project_memory import append_task_record, memory_transaction


def _multiprocess_memory_writer(memory_file, worker_index, writes_per_worker):
    for item_index in range(writes_per_worker):
        unique_id = f"{worker_index}-{item_index}"
        propose_decision(
            "Multiprocess decision " + unique_id,
            actor="multiprocess-test",
            memory_file=memory_file,
        )
        append_task_record(
            {
                "task_id": "MULTIPROCESS-TASK-" + unique_id,
                "task": "Multiprocess task " + unique_id,
            },
            memory_file=memory_file,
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

    def test_invalid_actor_does_not_resolve_decision_or_add_event(self):
        for invalid_actor in (None, "", "   "):
            with self.subTest(actor=invalid_actor):
                item = propose_decision(
                    "Actor validation",
                    actor="owner",
                    memory_file=self.memory_file,
                )
                before_events = list_decision_events(self.memory_file)

                with self.assertRaises(ValueError):
                    resolve_decision(
                        item["decision_id"],
                        "confirmed",
                        invalid_actor,
                        memory_file=self.memory_file,
                    )

                current = next(
                    decision
                    for decision in list_decisions(self.memory_file)
                    if decision["decision_id"] == item["decision_id"]
                )
                self.assertEqual(current["status"], "pending")
                self.assertFalse(current["approved"])
                self.assertEqual(list_decision_events(self.memory_file), before_events)

    def test_audit_limit_returns_latest_events(self):
        for index in range(4):
            propose_decision("Decision " + str(index), actor="owner", memory_file=self.memory_file)
        events = list_decision_events(self.memory_file, limit=2)
        self.assertEqual(len(events), 2)
        self.assertTrue(events[0]["title"].endswith("2"))
        self.assertTrue(events[1]["title"].endswith("3"))

    def test_non_positive_audit_limit_returns_no_events(self):
        propose_decision("One", actor="owner", memory_file=self.memory_file)
        self.assertEqual(list_decision_events(self.memory_file, limit=0), [])
        self.assertEqual(list_decision_events(self.memory_file, limit=-1), [])

    def test_concurrent_decision_and_history_writes_are_not_lost(self):
        decision_count = 24
        history_count = 24

        def add_decision(index):
            return propose_decision(
                "Concurrent decision " + str(index),
                actor="concurrency-test",
                memory_file=self.memory_file,
            )

        def add_history(index):
            return append_task_record(
                {"task_id": "TASK-" + str(index), "task": "Concurrent task " + str(index)},
                memory_file=self.memory_file,
            )

        jobs = []
        with ThreadPoolExecutor(max_workers=12) as pool:
            jobs.extend(pool.submit(add_decision, index) for index in range(decision_count))
            jobs.extend(pool.submit(add_history, index) for index in range(history_count))
            for job in jobs:
                job.result()

        data = json.loads(self.memory_file.read_text(encoding="utf-8"))
        self.assertEqual(len(data["decisions"]), decision_count)
        self.assertEqual(len(data["decision_events"]), decision_count)
        self.assertEqual(len(data["history"]), history_count)

    def test_multiprocess_decision_and_history_writes_are_not_lost(self):
        worker_count = 6
        writes_per_worker = 4
        context = multiprocessing.get_context("spawn")
        processes = [
            context.Process(
                target=_multiprocess_memory_writer,
                args=(str(self.memory_file), worker_index, writes_per_worker),
            )
            for worker_index in range(worker_count)
        ]

        for process in processes:
            process.start()

        deadline = time.monotonic() + 30
        for process in processes:
            process.join(max(0, deadline - time.monotonic()))

        still_running = [process for process in processes if process.is_alive()]
        for process in still_running:
            process.terminate()
        for process in still_running:
            process.join()

        self.assertFalse(still_running, "Multiprocess memory writes timed out.")
        self.assertEqual(
            [process.exitcode for process in processes],
            [0] * worker_count,
            "A multiprocess writer exited with an error.",
        )

        data = json.loads(self.memory_file.read_text(encoding="utf-8"))
        expected = worker_count * writes_per_worker
        self.assertEqual(len(data["decisions"]), expected)
        self.assertEqual(len(data["decision_events"]), expected)
        self.assertEqual(len(data["history"]), expected)

    def test_memory_transaction_can_be_nested_for_same_path(self):
        with memory_transaction(self.memory_file):
            with memory_transaction(self.memory_file):
                with memory_transaction(self.memory_file):
                    pass

    def test_memory_transaction_uses_same_lock_for_symlink_alias(self):
        self.memory_file.write_text(
            json.dumps({"history": [], "decisions": [], "decision_events": []}),
            encoding="utf-8",
        )
        alias = self.memory_file.with_name("project_history_alias.json")
        try:
            alias.symlink_to(self.memory_file)
        except (NotImplementedError, OSError):
            self.skipTest("Symlinks are unavailable in this environment.")

        with memory_transaction(self.memory_file):
            with memory_transaction(alias):
                pass


if __name__ == "__main__":
    unittest.main()
