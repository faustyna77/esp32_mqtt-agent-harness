"""What the user has wired to which GPIO, remembered between sessions, per device."""
import json
import os
import re
from pathlib import Path

from config import load_configuration

MEMORY_DIR = Path(__file__).resolve().parents[1] / ".sessions"
MAX_LABEL = 80


def memory_path():
    load_configuration()
    device = re.sub(r"[^A-Za-z0-9_-]", "_", os.getenv("MQTT_DEVICE_ID", "esp32-001"))
    return MEMORY_DIR / f"pins-{device}.json"


def load_pins():
    try:
        data = json.loads(memory_path().read_text(encoding="utf-8"))
        return {int(pin): str(label) for pin, label in data.items()}
    except FileNotFoundError:
        return {}


def _save(pins):
    path = memory_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(pins, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def remember_pin(pin, label):
    label = " ".join("".join(c if c.isprintable() else " " for c in label).split())[:MAX_LABEL]
    if not 0 <= pin <= 39 or not label:
        return {"success": False, "error": "Podaj GPIO 0-39 i opis"}
    pins = load_pins()
    pins[pin] = label
    _save(pins)
    return {"success": True, "pin": pin, "label": label}


def forget_pin(pin):
    pins = load_pins()
    if pins.pop(pin, None) is None:
        return {"success": False, "error": f"GPIO {pin} nie ma zapisanego opisu"}
    _save(pins)
    return {"success": True, "pin": pin}


def describe_pins():
    return "\n".join(f"GPIO {pin}: {label}" for pin, label in sorted(load_pins().items()))
