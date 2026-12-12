import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tracker.app import create_app


class TrackerDeviceApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.app = create_app(Path(self.temporary.name) / "tracker.sqlite3")
        self.client = TestClient(self.app)

    def tearDown(self):
        self.temporary.cleanup()

    def test_device_can_be_created_and_listed(self):
        response = self.client.post(
            "/api/devices",
            json={
                "device_id": "esp32-lab-01",
                "name": "Laboratorium",
                "description": "Płyta testowa",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["device_id"], "esp32-lab-01")
        self.assertEqual(response.json()["status"], "unknown")

        response = self.client.get("/api/devices")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["name"], "Laboratorium")

    def test_device_detail_and_delete(self):
        self.client.post(
            "/api/devices",
            json={"device_id": "esp32-01", "name": "Board"},
        )
        response = self.client.get("/api/devices/esp32-01")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["description"], "")

        response = self.client.delete("/api/devices/esp32-01")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.get("/api/devices/esp32-01").status_code, 404)

    def test_duplicate_device_id_is_rejected(self):
        payload = {"device_id": "esp32-01", "name": "Board"}
        self.assertEqual(self.client.post("/api/devices", json=payload).status_code, 201)
        response = self.client.post("/api/devices", json=payload)
        self.assertEqual(response.status_code, 409)

    def test_command_history_can_be_started_via_api(self):
        self.client.post("/api/devices", json={"device_id": "esp32-01", "name": "Board"})
        response = self.client.post(
            "/api/devices/esp32-01/commands",
            json={"command_id": "cmd-api", "action": "led_on", "parameters": {}},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "sent")

    def test_command_response_can_be_recorded_via_api(self):
        self.client.post("/api/devices", json={"device_id": "esp32-01", "name": "Board"})
        self.client.post(
            "/api/devices/esp32-01/commands",
            json={"command_id": "cmd-response", "action": "led_on", "parameters": {}},
        )
        response = self.client.post(
            "/api/devices/esp32-01/commands/cmd-response/response",
            json={"command_id": "cmd-response", "success": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["updated"])

    def test_dashboard_route_exposes_tracker_controls(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertIn("ESP32 Tracker", response.text)
        self.assertIn("Odśwież", response.text)

    def test_invalid_device_id_is_rejected(self):
        response = self.client.post(
            "/api/devices",
            json={"device_id": "bad id", "name": "Board"},
        )
        self.assertEqual(response.status_code, 422)

    def test_heartbeat_marks_registered_device_online(self):
        self.client.post(
            "/api/devices",
            json={"device_id": "esp32-01", "name": "Board"},
        )
        repository = self.app.state.repository
        self.assertTrue(
            repository.record_heartbeat(
                {
                    "device_id": "esp32-01",
                    "protocol_version": 2,
                    "firmware_version": "0.2.0",
                    "uptime_seconds": 42,
                    "wifi_rssi": -58,
                }
            )
        )
        response = self.client.get("/api/devices/esp32-01")
        self.assertEqual(response.json()["status"], "online")
        self.assertEqual(response.json()["firmware_version"], "0.2.0")
        self.assertEqual(response.json()["protocol_version"], 2)
        self.assertIsNotNone(response.json()["last_seen"])

    def test_heartbeat_for_unknown_device_is_ignored(self):
        repository = self.app.state.repository
        self.assertFalse(repository.record_heartbeat({"device_id": "unknown"}))


if __name__ == "__main__":
    unittest.main()
