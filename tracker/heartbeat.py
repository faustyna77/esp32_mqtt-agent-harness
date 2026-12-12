"""MQTT heartbeat ingestion for the tracker."""

import json
import os
import threading

import paho.mqtt.client as mqtt

from .database import DeviceRepository


HEARTBEAT_TOPIC = "devices/+/heartbeat"
RESPONSE_TOPIC = "devices/+/responses"


def handle_heartbeat_message(
    repository: DeviceRepository, topic: str, payload: bytes
) -> bool:
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != "devices" or parts[2] != "heartbeat":
        return False
    try:
        heartbeat = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(heartbeat, dict) or heartbeat.get("device_id") != parts[1]:
        return False
    return repository.record_heartbeat(heartbeat)


def handle_response_message(
    repository: DeviceRepository, topic: str, payload: bytes
) -> bool:
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != "devices" or parts[2] != "responses":
        return False
    try:
        response = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(response, dict) or not response.get("command_id"):
        return False
    command = repository.list_commands(parts[1], limit=500)
    if not any(row["command_id"] == response["command_id"] for row in command):
        return False
    return repository.complete_command(response["command_id"], response)


class MqttHeartbeatListener:
    def __init__(
        self,
        repository: DeviceRepository,
        host: str,
        port: int = 8883,
        username: str = "",
        password: str = "",
        ca_file: str = "",
    ):
        self.repository = repository
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.ca_file = ca_file
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"tracker-heartbeat-{os.getpid()}",
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self._thread_started = False

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe([(HEARTBEAT_TOPIC, 1), (RESPONSE_TOPIC, 1)])

    def _on_message(self, client, userdata, message):
        if message.topic.endswith("/heartbeat"):
            handle_heartbeat_message(self.repository, message.topic, message.payload)
        elif message.topic.endswith("/responses"):
            handle_response_message(self.repository, message.topic, message.payload)

    def start(self) -> None:
        if self.username:
            self.client.username_pw_set(self.username, self.password)
        self.client.tls_set(ca_certs=self.ca_file or None)
        self.client.connect(self.host, self.port, keepalive=30)
        self.client.loop_start()
        self._thread_started = True

    def stop(self) -> None:
        self.client.disconnect()
        if self._thread_started:
            self.client.loop_stop()
            self._thread_started = False


def listener_from_environment(repository: DeviceRepository) -> MqttHeartbeatListener | None:
    if os.getenv("TRACKER_MQTT_ENABLED", "0") != "1":
        return None
    host = os.getenv("TRACKER_MQTT_HOST")
    if not host:
        raise ValueError("TRACKER_MQTT_HOST is required when MQTT is enabled")
    return MqttHeartbeatListener(
        repository,
        host=host,
        port=int(os.getenv("TRACKER_MQTT_PORT", "8883")),
        username=os.getenv("TRACKER_MQTT_USERNAME", ""),
        password=os.getenv("TRACKER_MQTT_PASSWORD", ""),
        ca_file=os.getenv("TRACKER_MQTT_CA_FILE", ""),
    )
