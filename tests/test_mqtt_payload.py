import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path


os.environ.setdefault("MQTT_HOST", "test-host")
os.environ.setdefault("MQTT_USERNAME", "test-user")
os.environ.setdefault("MQTT_PASSWORD", "test-password")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

from mqtt_client import build_command_payload
from esp32_tools import i2c_read, i2c_write, read_bme280_temperature


class BuildCommandPayloadTests(unittest.TestCase):
    def test_includes_action_command_id_and_parameters(self):
        payload = build_command_payload(
            "command-123",
            "digital_write",
            pin=25,
            state="high",
            duration_seconds=10,
        )

        self.assertEqual(
            payload,
            {
                "command_id": "command-123",
                "action": "digital_write",
                "pin": 25,
                "state": "high",
                "duration_seconds": 10,
            },
        )

    def test_omits_optional_parameters_set_to_none(self):
        payload = build_command_payload(
            "command-123",
            "pwm_write",
            pin=26,
            duty=128,
            duration_seconds=None,
        )

        self.assertNotIn("duration_seconds", payload)
        self.assertEqual(payload["duty"], 128)

    @patch("esp32_tools.send_command")
    def test_i2c_write_passes_user_bus_configuration(self, send):
        i2c_write(25, 26, 0x76, 0x20, [0x68, 1], frequency_hz=400000)
        send.assert_called_once_with(
            "i2c_write",
            sda_pin=25,
            scl_pin=26,
            address=0x76,
            register=0x20,
            data=[0x68, 1],
            frequency_hz=400000,
        )

    @patch("esp32_tools.send_command")
    def test_i2c_read_passes_length_and_default_frequency(self, send):
        i2c_read(25, 26, 0x76, 0xFA, 3)
        send.assert_called_once_with(
            "i2c_read",
            sda_pin=25,
            scl_pin=26,
            address=0x76,
            register=0xFA,
            length=3,
            frequency_hz=100000,
        )

    @patch("esp32_tools.send_command")
    def test_reads_bme280_temperature_from_calibration_and_raw_registers(self, send):
        def response(action, **kwargs):
            if action == "i2c_read" and kwargs["register"] == 0xD0:
                return {"success": True, "data": [0x60]}
            if action == "i2c_read" and kwargs["register"] == 0x88:
                return {"success": True, "data": [0x70, 0x6B, 0x43, 0x67, 0x18, 0xFC]}
            if action == "i2c_read" and kwargs["register"] == 0xFA:
                return {"success": True, "data": [0x7E, 0xED, 0x00]}
            raise AssertionError(kwargs)

        send.side_effect = response
        result = read_bme280_temperature(25, 26, 0x76)
        self.assertEqual(result["sensor"], "bme280")
        self.assertAlmostEqual(result["temperature_c"], 25.08, places=2)
        self.assertEqual(send.call_count, 3)


if __name__ == "__main__":
    unittest.main()
