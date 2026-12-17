import json
import multiprocessing
import os
import stat
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from core import coordinator, project_memory
from core.decision_memory import (
    list_decision_events,
    list_decisions,
    propose_decision,
    resolve_decision,
)
from core.project_memory import (
    append_task_record,
    load_project_memory,
    memory_transaction,
    initialize_project_memory,
)
from core.report_builder import REPORT_VERSION, build_report, save_report


def _multiprocess_memory_writer(memory_file, worker_index, writes_per_worker, barrier):
    barrier.wait(timeout=20)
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


def _transaction_waiter(
    memory_file, entered, release=None, attempting=None, start_attempt=None
):
    if attempting is not None:
        attempting.set()
    if start_attempt is not None and not start_attempt.wait(10):
        raise TimeoutError("Timed out waiting for permission to attempt the lock.")
    with memory_transaction(memory_file):
        entered.set()
        if release is not None and not release.wait(10):
            raise TimeoutError("Timed out waiting to release memory transaction.")


def _try_resolve(memory_file, decision_id, status):
    try:
        resolve_decision(decision_id, status, "concurrency-test", memory_file=memory_file)
        return status
    except ValueError:
        return "rejected_by_state"


class DecisionAuditV11Tests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory_file = Path(self.temp_dir.name) / "project_history.json"
        initialize_project_memory(self.memory_file)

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
        for invalid_actor in (None, "", "   ", 123, False, ["owner"]):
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
                    decision for decision in list_decisions(self.memory_file)
                    if decision["decision_id"] == item["decision_id"]
                )
                self.assertEqual(current["status"], "pending")
                self.assertFalse(current["approved"])
                self.assertEqual(list_decision_events(self.memory_file), before_events)

    def test_proposal_actor_is_optional_but_must_be_string_when_provided(self):
        item = propose_decision("Optional actor", memory_file=self.memory_file)
        self.assertIsNone(item["actor"])
        with self.assertRaises(ValueError):
            propose_decision("Invalid actor", actor=123, memory_file=self.memory_file)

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

    def test_two_threads_confirm_and_reject_only_one_terminal_state(self):
        item = propose_decision("Racing decision", actor="owner", memory_file=self.memory_file)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda status: _try_resolve(self.memory_file, item["decision_id"], status),
                ("confirmed", "rejected"),
            ))
        self.assertEqual(results.count("rejected_by_state"), 1)
        stored = next(
            decision for decision in list_decisions(self.memory_file)
            if decision["decision_id"] == item["decision_id"]
        )
        self.assertIn(stored["status"], ("confirmed", "rejected"))
        terminal_events = [
            event for event in list_decision_events(self.memory_file)
            if event["decision_id"] == item["decision_id"]
            and event["event_type"] in ("confirmed", "rejected")
        ]
        self.assertEqual(len(terminal_events), 1)
        self.assertEqual(terminal_events[0]["event_type"], stored["status"])

    def test_multiprocess_decision_and_history_writes_are_not_lost(self):
        worker_count = 6
        writes_per_worker = 8
        context = multiprocessing.get_context("spawn")
        barrier = context.Barrier(worker_count)
        processes = [
            context.Process(
                target=_multiprocess_memory_writer,
                args=(str(self.memory_file), worker_index, writes_per_worker, barrier),
            )
            for worker_index in range(worker_count)
        ]
        for process in processes:
            process.start()

        deadline = time.monotonic() + 45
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

    def test_memory_transaction_rejects_nesting_and_releases_outer_lock(self):
        with memory_transaction(self.memory_file):
            with self.assertRaisesRegex(RuntimeError, "Nested memory transactions"):
                with memory_transaction(self.memory_file):
                    self.fail("Nested transaction unexpectedly entered.")
        acquired = threading.Event()
        worker = threading.Thread(
            target=lambda: _transaction_waiter(self.memory_file, acquired),
            daemon=True,
        )
        worker.start()
        self.assertTrue(acquired.wait(3), "Outer lock was not released after nested rejection.")
        worker.join(timeout=1)

    def _create_symlink(self):
        self.memory_file.write_text(
            json.dumps({"history": [], "decisions": [], "decision_events": []}),
            encoding="utf-8",
        )
        alias = self.memory_file.with_name("project_history_alias.json")
        try:
            alias.symlink_to(self.memory_file)
        except (NotImplementedError, OSError):
            self.skipTest("Symlinks are unavailable in this environment.")
        return alias

    def test_thread_using_symlink_alias_waits_for_real_path_lock(self):
        alias = self._create_symlink()
        entered = threading.Event()
        completed = threading.Event()

        with memory_transaction(self.memory_file):
            worker = threading.Thread(
                target=lambda: _transaction_waiter(alias, entered),
                daemon=True,
            )
            worker.start()
            self.assertFalse(entered.wait(0.5), "Alias transaction bypassed the in-process lock.")
        self.assertTrue(entered.wait(3), "Alias transaction did not acquire the lock after release.")
        completed.set()
        worker.join(timeout=1)
        self.assertTrue(alias.is_symlink())

    def test_separate_process_using_symlink_alias_waits_for_file_lock(self):
        alias = self._create_symlink()
        context = multiprocessing.get_context("spawn")
        entered = context.Event()
        release = context.Event()
        attempting = context.Event()
        start_attempt = context.Event()
        process = context.Process(
            target=_transaction_waiter,
            args=(str(alias), entered, release, attempting, start_attempt),
        )
        with memory_transaction(self.memory_file):
            process.start()
            self.assertTrue(attempting.wait(10), "Separate process did not reach the lock-attempt barrier.")
            start_attempt.set()
            self.assertFalse(entered.wait(0.75), "Separate process bypassed the canonical file lock.")
        try:
            self.assertTrue(entered.wait(5), "Separate process did not acquire lock after release.")
        finally:
            release.set()
            process.join(timeout=5)
            if process.is_alive():
                process.terminate()
                process.join()
        self.assertEqual(process.exitcode, 0)

    @unittest.skipUnless(os.name == "posix", "POSIX file mode semantics are required.")
    def test_atomic_memory_write_preserves_existing_file_permissions(self):
        self.memory_file.write_text(
            json.dumps({"history": [], "decisions": [], "decision_events": []}),
            encoding="utf-8",
        )
        self.memory_file.chmod(0o644)
        append_task_record(
            {"task_id": "MODE-TASK", "task": "Preserve permissions"},
            memory_file=self.memory_file,
        )
        self.assertEqual(stat.S_IMODE(self.memory_file.stat().st_mode), 0o644)

    def test_write_through_symlink_preserves_alias_and_updates_target(self):
        alias = self._create_symlink()
        append_task_record(
            {"task_id": "SYMLINK-TASK", "task": "Write through alias"},
            memory_file=alias,
        )
        self.assertTrue(alias.is_symlink(), "Writing replaced the symlink itself.")
        target_data = json.loads(self.memory_file.read_text(encoding="utf-8"))
        alias_data = json.loads(alias.read_text(encoding="utf-8"))
        self.assertEqual(target_data, alias_data)
        self.assertEqual(target_data["history"][0]["task_id"], "SYMLINK-TASK")

    def test_history_limit_validation_and_malformed_entries(self):
        for invalid_limit in (None, -1, True, 1.5, "5"):
            with self.subTest(limit=invalid_limit):
                with self.assertRaisesRegex(ValueError, "history_limit"):
                    load_project_memory(self.memory_file, history_limit=invalid_limit)

        for collection in ("history", "decisions", "decision_events"):
            self.memory_file.write_text(
                json.dumps({collection: ["not-an-object"]}),
                encoding="utf-8",
            )
            result = load_project_memory(self.memory_file)
            self.assertFalse(result["memory_available"])
            self.assertEqual(result["error"], "ValueError")

    def test_history_limit_zero_and_positive_are_consistent(self):
        for index in range(3):
            append_task_record(
                {"task_id": "HISTORY-" + str(index), "task": "History " + str(index)},
                memory_file=self.memory_file,
            )
        self.assertEqual(load_project_memory(self.memory_file, history_limit=0)["history"], [])
        self.assertEqual(
            len(load_project_memory(self.memory_file, history_limit=2)["history"]),
            2,
        )


    def test_append_task_record_retry_updates_existing_task_instead_of_duplicating(self):
        first = append_task_record(
            {"task_id": "IDEMPOTENT-TASK", "task": "Retry-safe task", "report_path": None},
            memory_file=self.memory_file,
        )
        second = append_task_record(
            {
                "task_id": "IDEMPOTENT-TASK",
                "task": "Retry-safe task",
                "report_path": "reports/final_report_IDEMPOTENT-TASK.json",
                "status": "completed_with_errors",
            },
            memory_file=self.memory_file,
        )
        saved = json.loads(self.memory_file.read_text(encoding="utf-8"))
        self.assertEqual(len(saved["history"]), 1)
        self.assertEqual(second["report_path"], "reports/final_report_IDEMPOTENT-TASK.json")
        self.assertEqual(saved["history"][0]["status"], "completed_with_errors")
        self.assertEqual(first["completed_at"], second["completed_at"])
        with self.assertRaisesRegex(ValueError, "Task ID collision"):
            append_task_record(
                {"task_id": "IDEMPOTENT-TASK", "task": "A different task"},
                memory_file=self.memory_file,
            )



class CoordinatorPostProcessingTests(unittest.TestCase):
    def test_report_retry_success_updates_memory_report_path(self):
        with tempfile.TemporaryDirectory() as directory:
            memory_file = Path(directory) / "project_history.json"
            project_memory.initialize_project_memory(memory_file)
            task_record = {"task_id": "REPORT-RETRY-TASK", "task": "Test report path retry"}
            report = {
                "report_version": REPORT_VERSION,
                "final_report_generated": True,
                "mode": "mock",
                "errors": [],
                "model_contributions": {},
            }
            report_path = Path(directory) / "reports" / "final_report_REPORT-RETRY-TASK.json"
            append_calls = []

            def append_to_test_memory(item):
                append_calls.append(dict(item))
                return project_memory.append_task_record(item, memory_file=memory_file)

            with (
                patch.object(coordinator, "load_memory", return_value={"memory_available": True}),
                patch.object(coordinator, "create_task", return_value=task_record),
                patch.object(coordinator, "run_workflow", return_value=[]),
                patch.object(coordinator, "build_report", return_value=report),
                patch.object(
                    coordinator,
                    "save_report",
                    side_effect=[OSError("initial save failed"), report_path],
                ),
                patch.object(coordinator, "update_task"),
                patch.object(coordinator, "append_task_record", side_effect=append_to_test_memory),
                patch.object(coordinator, "get_all_stages", return_value=[]),
            ):
                result = coordinator.prepare_task("Test report path retry")

            saved = json.loads(memory_file.read_text(encoding="utf-8"))
            self.assertEqual(result["report_saved"], str(report_path))
            self.assertEqual(len(saved["history"]), 1)
            self.assertEqual(saved["history"][0]["report_path"], str(report_path))
            self.assertEqual(len(append_calls), 2)

    def test_memory_append_failure_is_retried_once_without_duplicate_history(self):
        with tempfile.TemporaryDirectory() as directory:
            memory_file = Path(directory) / "project_history.json"
            project_memory.initialize_project_memory(memory_file)
            task_record = {"task_id": "MEMORY-RETRY-TASK", "task": "Test memory retry"}
            report = {
                "report_version": REPORT_VERSION,
                "final_report_generated": True,
                "mode": "mock",
                "errors": [],
                "model_contributions": {},
            }
            report_path = Path(directory) / "final_report_MEMORY-RETRY-TASK.json"
            attempts = {"count": 0}

            def flaky_append(item):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise OSError("temporary memory write failure")
                return project_memory.append_task_record(item, memory_file=memory_file)

            with (
                patch.object(coordinator, "load_memory", return_value={"memory_available": True}),
                patch.object(coordinator, "create_task", return_value=task_record),
                patch.object(coordinator, "run_workflow", return_value=[]),
                patch.object(coordinator, "build_report", return_value=report),
                patch.object(coordinator, "save_report", return_value=report_path),
                patch.object(coordinator, "update_task"),
                patch.object(coordinator, "append_task_record", side_effect=flaky_append),
                patch.object(coordinator, "get_all_stages", return_value=[]),
            ):
                result = coordinator.prepare_task("Test memory retry")

            saved = json.loads(memory_file.read_text(encoding="utf-8"))
            self.assertEqual(attempts["count"], 2)
            self.assertEqual(len(saved["history"]), 1)
            self.assertEqual(saved["history"][0]["report_path"], str(report_path))
            self.assertEqual(result["status"], "completed_with_errors")

    def test_memory_append_failure_does_not_turn_completed_work_into_total_failure(self):
        task_record = {"task_id": "POSTPROCESS-TASK", "task": "Test isolated post-processing"}
        report = {
            "report_version": REPORT_VERSION,
            "final_report_generated": True,
            "mode": "mock",
            "errors": [],
            "model_contributions": {},
        }
        report_path = Path("reports/final_report_POSTPROCESS-TASK.json")
        with (
            patch.object(coordinator, "load_memory", return_value={"memory_available": True}),
            patch.object(coordinator, "create_task", return_value=task_record),
            patch.object(coordinator, "run_workflow", return_value=[]),
            patch.object(coordinator, "build_report", return_value=report),
            patch.object(coordinator, "save_report", return_value=report_path) as save_report_mock,
            patch.object(coordinator, "update_task") as update_task_mock,
            patch.object(
                coordinator,
                "append_task_record",
                side_effect=ValueError("Malformed project memory entry."),
            ),
            patch.object(coordinator, "get_all_stages", return_value=[]),
        ):
            result = coordinator.prepare_task("Test isolated post-processing")

        self.assertEqual(result["status"], "completed_with_errors")
        self.assertEqual(result["report_saved"], str(report_path))
        self.assertTrue(result["final_report"]["final_report_generated"])
        self.assertEqual(len(result["final_report"]["post_processing_errors"]), 2)
        self.assertIn("Malformed project memory entry", result["final_report"]["post_processing_errors"][0]["error"])
        self.assertEqual(
            result["final_report"]["post_processing_errors"][1]["stage"],
            "append_project_memory_retry",
        )
        self.assertGreaterEqual(save_report_mock.call_count, 2)
        self.assertEqual(update_task_mock.call_args_list[-1].kwargs["status"], "completed_with_errors")


class ReportBuilderV111Tests(unittest.TestCase):
    def test_mock_synthesis_is_not_counted_as_a_completed_model_stage(self):
        stages = [
            {
                "stage": 1,
                "name": "Independent analysis",
                "results": [{
                    "model": "ChatGPT",
                    "mode": "mock",
                    "status": "simulated",
                    "response": "mock result",
                }],
            },
            {
                "stage": 5,
                "name": "Final synthesis",
                "results": {
                    "synthesis": {
                        "status": "not_run_mock",
                        "mode": "mock",
                        "enabled": False,
                    }
                },
            },
        ]
        report = build_report("Test task", stages)
        self.assertEqual(report["model_stages_completed"], 0)
        self.assertEqual(report["model_stages_total"], 1)
        self.assertEqual(report["model_stages_simulated"], 1)
        self.assertEqual(report["stages_completed"], 0)
        self.assertTrue(report["final_report_generated"])
        self.assertEqual(report["semantic_synthesis_status"], "not_run_mock")
        self.assertEqual(report["stage_details"][1]["status"], "not_run_mock")
        self.assertIn("policy", report["quality_control"])
        self.assertNotIn("disagreements_preserved", report["quality_control"])

    def test_two_task_reports_are_saved_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("core.report_builder.BASE", Path(directory)):
                first = save_report({"task": "first"}, "TASK-ONE")
                second = save_report({"task": "second"}, "TASK-TWO")
                self.assertNotEqual(first, second)
                self.assertTrue(first.exists())
                self.assertTrue(second.exists())
                self.assertEqual(json.loads(first.read_text(encoding="utf-8"))["task"], "first")
                self.assertEqual(json.loads(second.read_text(encoding="utf-8"))["task"], "second")

    def test_report_requires_safe_task_identifier(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("core.report_builder.BASE", Path(directory)):
                with self.assertRaises(ValueError):
                    save_report({"task": "unsafe"}, "...")


if __name__ == "__main__":
    unittest.main()
