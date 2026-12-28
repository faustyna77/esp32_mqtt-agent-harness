
import os
import json
import uuid
import threading

import paho.mqtt.client as mqtt
from config import load_configuration
from serial_transport import shared_link
from tracker_client import TrackerClient


def build_command_payload(command_id, action, **parameters):
    payload = {
        "command_id": command_id,
        "action": action,
    }
    payload.update(
        {
            name: value
            for name, value in parameters.items()
            if value is not None
        }
    )
    return payload


def send_command(action, timeout=15, **parameters):
    load_configuration()
    usb = os.getenv("ESP32_TRANSPORT", "mqtt").lower() == "usb"
    host = os.getenv("MQTT_HOST")
    if not usb and not host:
        raise ValueError("Ustaw MQTT_HOST w agent/.env lub uruchom python configure.py")
    port = int(os.getenv("MQTT_PORT", "8883"))
    device_id = os.getenv("MQTT_DEVICE_ID", "esp32-001")
    command_topic = f"devices/{device_id}/commands"
    response_topic = f"devices/{device_id}/responses"
    command_id = str(uuid.uuid4())
    tracker = TrackerClient.from_environment(device_id)
    payload = json.dumps(build_command_payload(command_id, action, **parameters),
                         ensure_ascii=False, separators=(",", ":"))
    if len(payload.encode("utf-8")) > 4096:
        raise ValueError("Polecenie przekracza limit 4096 bajtow firmware")
    if tracker:
        tracker.record_command(command_id, action, parameters)
    if usb:
        link = shared_link(os.getenv("ESP32_SERIAL_PORT"))
        result = link.command(payload, command_id, timeout)
        if "error" in result and "success" not in result:
            raise RuntimeError(result["error"])
        if tracker:
            tracker.complete_command(command_id, result)
        return result
    finished = threading.Event()
    result = {}
    published = False

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            client.subscribe(response_topic, qos=1)
        else:
            result["error"] = f"MQTT connect: {reason_code}"
            finished.set()

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal published
        # Subskrypcja gotowa: można wysłać polecenie.
        if any(code.is_failure for code in reason_codes):
            result["error"] = "Subskrypcja odrzucona"
            finished.set()
            return

        if published:
            return
        published = True

        info = client.publish(
            command_topic,
            payload,
            qos=1,
            retain=False
        )

        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            result["error"] = f"Publish error: {info.rc}"
            finished.set()

    def on_message(client, userdata, message):
        try:
            data = json.loads(message.payload.decode())

            if isinstance(data, dict) and data.get("command_id") == command_id:
                result.update(data)
                finished.set()
        except (ValueError, UnicodeDecodeError):
            pass

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"python-{uuid.uuid4().hex[:12]}"
    )

    username = os.getenv("MQTT_USERNAME", "")
    if username:
        client.username_pw_set(username, os.getenv("MQTT_PASSWORD", ""))
    client.tls_set(ca_certs=os.getenv("MQTT_CA_FILE") or None)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message

    try:
        client.connect(host, port, keepalive=30)
        client.loop_start()

        if not finished.wait(timeout):
            raise TimeoutError(
                "Brak potwierdzenia od ESP32 przez MQTT"
            )

        if "error" in result and "success" not in result:
            raise RuntimeError(result["error"])

        if tracker:
            tracker.complete_command(command_id, result)
        return result

    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    print(send_command("get_led_state"))
