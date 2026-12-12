import json
import tempfile
import unittest
from pathlib import Path

from tracker.database import DeviceRepository
from tracker.heartbeat import handle_heartbeat_message


class HeartbeatMessageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repository = DeviceRepository(Path(temporary.name) / "tracker.sqlite3")
        self.repository.create("esp32-01", "Board", "")

    def test_valid_topic_and_payload_update_device(self):
        accepted = handle_heartbeat_message(
            self.repository,
            "devices/esp32-01/heartbeat",
            json.dumps(
                {
                    "device_id": "esp32-01",
                    "protocol_version": 2,
                    "firmware_version": "0.2.0",
                    "uptime_seconds": 10,
                    "wifi_rssi": -55,
                }
            ).encode(),
        )
        self.assertTrue(accepted)
        self.assertEqual(self.repository.get("esp32-01")["status"], "online")

    def test_mismatched_topic_and_payload_are_rejected(self):
        accepted = handle_heartbeat_message(
            self.repository,
            "devices/esp32-01/heartbeat",
            b'{"device_id":"esp32-02"}',
        )
        self.assertFalse(accepted)
        self.assertEqual(self.repository.get("esp32-01")["status"], "unknown")

    def test_malformed_payload_is_rejected(self):
        self.assertFalse(
            handle_heartbeat_message(
                self.repository,
                "devices/esp32-01/heartbeat",
                b"not-json",
            )
        )


if __name__ == "__main__":
    unittest.main()
