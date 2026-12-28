import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

from dotenv import dotenv_values

import serial_transport
from mqtt_client import send_command
from serial_transport import SerialLink
from setup_wizard import run_setup, wait_for_mqtt


class FakeBoard:
    def __init__(self, silent=False):
        self.output = b""
        self.lines = []
        self.silent = silent

    @property
    def in_waiting(self):
        return len(self.output)

    def reset_input_buffer(self):
        self.output = b""

    def write(self, data):
        line = data.decode().strip()
        self.lines.append(line)
        if self.silent:
            return
        if line == "@info":
            reply = {"success": True, "type": "info", "device_id": "esp32-a1b2c3"}
        elif line.startswith("@cmd "):
            reply = {"command_id": json.loads(line[5:])["command_id"], "success": True, "state": 1}
        else:
            reply = {"success": True, "type": "config"}
        self.output = b"I (10) log\n@res {broken\n@res " + json.dumps(reply).encode() + b"\r\n"

    def read(self, size):
        chunk, self.output = self.output[:7], self.output[7:]
        return chunk

    def close(self):
        pass


class SerialTest(unittest.TestCase):
    def test_skips_logs_and_reassembles_the_reply(self):
        board = FakeBoard()
        link = SerialLink("fake", opener=lambda port: board)
        reply = link.command('{"command_id":"7","action":"led_on"}', "7", timeout=1)
        self.assertEqual(reply["state"], 1)
        self.assertEqual(board.lines[0], "@info")

    def test_silent_board_times_out(self):
        link = SerialLink("fake", opener=lambda port: FakeBoard(silent=True))
        with self.assertRaises(TimeoutError):
            link.info(timeout=0)

    def test_usb_transport_needs_no_mqtt(self):
        link = SerialLink("fake", opener=lambda port: FakeBoard())
        with patch.dict("os.environ", {"ESP32_TRANSPORT": "usb"}, clear=True), \
                patch("mqtt_client.load_configuration"), \
                patch.object(serial_transport, "_link", link):
            self.assertEqual(send_command("get_led_state", timeout=1)["state"], 1)


class Link:
    def __init__(self, states):
        self.states = list(states)
        self.settings = None

    def info(self):
        return {"device_id": "esp32-a1b2c3", **(self.states.pop(0) if self.states else {})}

    def configure(self, settings):
        self.settings = settings

    def close(self):
        pass


class WizardTest(unittest.TestCase):
    def run_wizard(self, answers, secrets, link, path):
        answers, secrets = iter(answers), iter(secrets)
        with patch("setup_wizard.time.sleep"):
            return run_setup(ask=lambda _: next(answers), secret=lambda _: next(secrets),
                             out=lambda _: None, env_path=path, ports=lambda: ["fake"],
                             link_factory=lambda port: link, firmware_dir=path.parent)

    def test_usb_setup_writes_private_env(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            self.assertTrue(self.run_wizard(["", "model-x", "1"], ["key"], Link([]), path))
            values = dotenv_values(path)
            self.assertEqual(values["ESP32_TRANSPORT"], "usb")
            self.assertEqual(values["MQTT_DEVICE_ID"], "esp32-a1b2c3")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_wifi_setup_sends_settings_to_the_board(self):
        link = Link([{}, {"pending": True, "mqtt_connected": True}])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            answers = ["", "model-x", "2", "Dom", "broker.example", "", "user"]
            self.assertTrue(self.run_wizard(answers, ["key", "wifi pass", "mq"], link, path))
        self.assertEqual(link.settings["wifi_password"], "wifi pass")
        self.assertEqual(link.settings["mqtt_port"], 8883)

    def test_rollback_is_not_reported_as_success(self):
        link = Link([{"pending": False, "mqtt_connected": True}])
        with patch("setup_wizard.time.sleep"):
            self.assertFalse(wait_for_mqtt(link))


if __name__ == "__main__":
    unittest.main()
