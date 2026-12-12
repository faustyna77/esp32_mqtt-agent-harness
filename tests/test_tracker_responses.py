import json
import tempfile
import unittest
from pathlib import Path

from tracker.database import DeviceRepository
from tracker.heartbeat import handle_response_message


class ResponseMessageTests(unittest.TestCase):
    def test_response_completes_command_history(self):
        with tempfile.TemporaryDirectory() as tempdir:
            repo = DeviceRepository(Path(tempdir) / "tracker.sqlite3")
            repo.create("board-1", "Board", "")
            repo.record_command("board-1", "cmd-1", "led_on", {})
            payload = json.dumps({"command_id": "cmd-1", "success": True}).encode()
            self.assertTrue(
                handle_response_message(repo, "devices/board-1/responses", payload)
            )
            self.assertEqual(repo.list_commands("board-1")[0]["status"], "completed")

    def test_response_topic_and_id_must_match(self):
        with tempfile.TemporaryDirectory() as tempdir:
            repo = DeviceRepository(Path(tempdir) / "tracker.sqlite3")
            repo.create("board-1", "Board", "")
            repo.record_command("board-1", "cmd-1", "led_on", {})
            payload = b'{"command_id":"cmd-1","success":true}'
            self.assertFalse(
                handle_response_message(repo, "devices/other/responses", payload)
            )


if __name__ == "__main__":
    unittest.main()
