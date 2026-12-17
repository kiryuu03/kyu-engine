import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.project_memory import _atomic_write_json


class AtomicWriteCleanupTests(unittest.TestCase):
    def test_chmod_failure_removes_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "project_history.json"
            target.write_text('{"history": []}\n', encoding="utf-8")
            with patch("core.project_memory.os.chmod", side_effect=PermissionError("denied")):
                with self.assertRaises(PermissionError):
                    _atomic_write_json(target, {"history": [{"task_id": "new"}]})
            self.assertEqual(target.read_text(encoding="utf-8"), '{"history": []}\n')
            self.assertEqual(list(Path(directory).glob(".project_history.json.*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
