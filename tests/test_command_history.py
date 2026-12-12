import json
import tempfile
import unittest
from pathlib import Path

from tracker.database import DeviceRepository


class CommandHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.repo = DeviceRepository(Path(self.tempdir.name) / "tracker.sqlite3")
        self.repo.create("board-1", "Board", "")

    def tearDown(self):
        self.tempdir.cleanup()

    def test_records_and_lists_command_with_response(self):
        command = self.repo.record_command(
            "board-1", "cmd-1", "get_device_info", {"x": 1}
        )
        self.assertEqual(command["status"], "sent")
        self.repo.complete_command("cmd-1", {"success": True, "device_id": "board-1"})
        rows = self.repo.list_commands("board-1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "completed")
        self.assertEqual(json.loads(rows[0]["response_json"])["success"], True)

    def test_unknown_device_command_is_rejected(self):
        with self.assertRaises(ValueError):
            self.repo.record_command("missing", "cmd-2", "led_on", {})


if __name__ == "__main__":
    unittest.main()
