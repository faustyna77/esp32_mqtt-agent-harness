"""Protocol v2: the same JSON program is sent to the native C runtime."""
import json

from jsonschema import Draft202012Validator

OUTPUT_PINS = [2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33]
INPUT_PINS = [32, 33, 34, 35, 36, 39]


def object_schema(properties, required):
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def integer(minimum, maximum):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


STEP_SCHEMA = {"oneOf": [
    object_schema({
        "action": {"const": "digital_write"}, "pin": {"type": "integer", "enum": OUTPUT_PINS},
        "state": {"type": "string", "enum": ["high", "low"]},
    }, ["action", "pin", "state"]),
    object_schema({
        "action": {"const": "pwm_write"}, "pin": {"type": "integer", "enum": OUTPUT_PINS},
        "duty": integer(0, 255),
    }, ["action", "pin", "duty"]),
    object_schema({"action": {"const": "wait"}, "milliseconds": integer(20, 3600000)},
                  ["action", "milliseconds"]),
]}

RULE_SCHEMA = object_schema({
    "input": {"type": "string", "enum": ["digital", "analog"]},
    "pin": {"type": "integer", "enum": INPUT_PINS},
    "operator": {"type": "string", "enum": ["eq", "gt", "lt"]},
    "value": integer(0, 4095),
    "output_pin": {"type": "integer", "enum": OUTPUT_PINS},
    "output": {"type": "string", "enum": ["digital", "pwm"]},
    "on_value": integer(0, 255), "off_value": integer(0, 255),
    "mode": {"type": "string", "enum": ["level", "rising"]},
    "duration_ms": integer(20, 3600000),
}, ["input", "pin", "operator", "value", "output_pin", "output", "on_value", "off_value", "mode"])

PROGRAM_SCHEMA = object_schema({
    "name": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,32}$"},
    "autostart": {"type": "boolean", "default": False},
    "repeat": integer(0, 1000000),
    "steps": {"type": "array", "maxItems": 32, "items": STEP_SCHEMA},
    "rules": {"type": "array", "maxItems": 8, "items": RULE_SCHEMA},
}, ["name"])


def validate_program(program):
    errors = sorted(Draft202012Validator(PROGRAM_SCHEMA).iter_errors(program), key=lambda e: str(e.path))
    if errors:
        raise ValueError(f"Niepoprawny program: {errors[0].message}")
    steps, rules = program.get("steps", []), program.get("rules", [])
    if not steps and not rules:
        raise ValueError("Program wymaga steps lub rules")
    if steps and program.get("repeat", 1) == 0 and not any(s["action"] == "wait" for s in steps):
        raise ValueError("Petla repeat=0 wymaga wait")
    outputs = {s["pin"] for s in steps if s["action"] != "wait"}
    inputs = set()
    input_modes = {}
    for rule in rules:
        if rule["input"] == "digital" and rule["value"] > 1:
            raise ValueError("Wejscie cyfrowe: value 0 lub 1")
        if rule["output"] == "digital" and max(rule["on_value"], rule["off_value"]) > 1:
            raise ValueError("Wyjscie cyfrowe: on_value/off_value 0 lub 1")
        if rule["mode"] == "rising" and "duration_ms" not in rule:
            raise ValueError("Tryb rising wymaga duration_ms")
        if rule["mode"] == "level" and "duration_ms" in rule:
            raise ValueError("duration_ms tylko dla rising")
        if rule["output_pin"] in outputs:
            raise ValueError("Reguly i sekwencja musza miec rozne wyjscia")
        outputs.add(rule["output_pin"])
        if rule["pin"] in input_modes and input_modes[rule["pin"]] != rule["input"]:
            raise ValueError("Ten sam pin nie moze miec dwoch trybow wejscia")
        input_modes[rule["pin"]] = rule["input"]
        inputs.add(rule["pin"])
    if inputs & outputs:
        raise ValueError("Pin nie moze byc jednoczesnie wejsciem i wyjsciem")
    if len(json.dumps(program, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > 3072:
        raise ValueError("Program przekracza 3072 bajty")
    return program
