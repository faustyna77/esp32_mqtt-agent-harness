import json
import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "agent"))

from tracker_client import TrackerClient


class TrackerClientTests(unittest.TestCase):
    def test_records_command_and_completes_response(self):
        client = TrackerClient("http://tracker.test", "board-1")
        with patch("tracker_client.urllib.request.urlopen") as urlopen:
            client.record_command("cmd-1", "led_on", {})
            client.complete_command("cmd-1", {"success": True})
        self.assertEqual(urlopen.call_count, 2)
        first = urlopen.call_args_list[0].args[0]
        second = urlopen.call_args_list[1].args[0]
        self.assertEqual(first.full_url, "http://tracker.test/api/devices/board-1/commands")
        self.assertEqual(second.full_url, "http://tracker.test/api/devices/board-1/commands/cmd-1/response")
        self.assertEqual(json.loads(first.data)["command_id"], "cmd-1")

    def test_tracker_is_optional_when_url_is_missing(self):
        self.assertIsNone(TrackerClient.from_environment("board-1"))


if __name__ == "__main__":
    unittest.main()
