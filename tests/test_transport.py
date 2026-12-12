import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from mqtt_client import send_command


class TransportTests(unittest.TestCase):
    @patch.dict(os.environ, {"MQTT_HOST": "broker", "MQTT_DEVICE_ID": "board-2"}, clear=True)
    @patch("mqtt_client.load_configuration")
    @patch("mqtt_client.mqtt.Client")
    def test_correlates_response_and_does_not_republish_after_reconnect(self, factory, load):
        client = factory.return_value
        client.subscribe.side_effect = lambda topic, qos: client.on_subscribe(client, None, 1, [], None)

        def publish(topic, payload, **kwargs):
            command = json.loads(payload)
            wrong = {"command_id": "other", "success": True}
            client.on_message(client, None, NS(payload=json.dumps(wrong).encode()))
            response = {"command_id": command["command_id"], "success": False, "error": "Pin zajety"}
            client.on_message(client, None, NS(payload=json.dumps(response).encode()))
            return NS(rc=0)

        client.publish.side_effect = publish

        def loop_start():
            client.on_connect(client, None, None, 0, None)
            client.on_connect(client, None, None, 0, None)

        client.loop_start.side_effect = loop_start
        result = send_command("start_program", name="blink", timeout=0)
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "Pin zajety")
        client.publish.assert_called_once()
        self.assertEqual(client.publish.call_args.args[0], "devices/board-2/commands")
        client.subscribe.assert_any_call("devices/board-2/responses", qos=1)
        client.disconnect.assert_called_once()
        client.loop_stop.assert_called_once()

    @patch.dict(os.environ, {"MQTT_HOST": "broker"}, clear=True)
    @patch("mqtt_client.load_configuration")
    @patch("mqtt_client.mqtt.Client")
    def test_timeout_cleans_up_connection(self, factory, load):
        with self.assertRaises(TimeoutError):
            send_command("get_device_info", timeout=0)
        factory.return_value.disconnect.assert_called_once()
        factory.return_value.loop_stop.assert_called_once()

    @patch.dict(os.environ, {"MQTT_HOST": "broker"}, clear=True)
    @patch("mqtt_client.load_configuration")
    @patch("mqtt_client.mqtt.Client")
    def test_payload_limit_is_bytes_and_precedes_connect(self, factory, load):
        with self.assertRaisesRegex(ValueError, "4096"):
            send_command("save_program", program="ą" * 3000)
        factory.assert_not_called()
