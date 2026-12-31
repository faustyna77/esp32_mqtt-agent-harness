from esp32_tools import (
    get_device_info,
    save_program,
    list_programs,
    get_program,
    get_program_status,
    start_program,
    stop_program,
    delete_program,
    ANALOG_INPUT_PINS,
    INPUT_PINS,
    OUTPUT_PINS,
    get_led_state,
    read_analog_input,
    read_digital_input,
    set_digital_output,
    set_pwm_output,
    turn_led_off,
    turn_led_on,
    i2c_read,
    i2c_write,
    read_bme280_temperature,
)
from pin_memory import forget_pin, remember_pin
from program_schema import PROGRAM_SCHEMA, object_schema
from jsonschema import Draft202012Validator


TOOL_FUNCTIONS = {
    "get_device_info": get_device_info,
    "save_program": save_program,
    "list_programs": list_programs,
    "get_program": get_program,
    "get_program_status": get_program_status,
    "start_program": start_program,
    "stop_program": stop_program,
    "delete_program": delete_program,
    "get_led_state": get_led_state,
    "turn_led_on": turn_led_on,
    "turn_led_off": turn_led_off,
    "set_digital_output": set_digital_output,
    "read_digital_input": read_digital_input,
    "read_analog_input": read_analog_input,
    "set_pwm_output": set_pwm_output,
    "i2c_read": i2c_read,
    "i2c_write": i2c_write,
    "read_bme280_temperature": read_bme280_temperature,
    "remember_pin": remember_pin,
    "forget_pin": forget_pin,
}

# These drive pins, change what the board does or what the agent remembers, so the user has
# to approve each call. I2C reads are included: they drive the chosen SDA and SCL pins.
CONFIRM_TOOLS = {
    "save_program", "start_program", "stop_program", "delete_program",
    "turn_led_on", "turn_led_off", "set_digital_output", "set_pwm_output", "i2c_write", "i2c_read", "read_bme280_temperature",
    "remember_pin", "forget_pin",
}


def needs_confirmation(name, arguments):
    """The firmware turns a pin into an input to read it, which switches off whatever an
    output-capable pin (GPIO 32, 33) was driving. Such a read is a hardware change."""
    if name in ("read_digital_input", "read_analog_input"):
        return arguments.get("pin") in OUTPUT_PINS
    return name in CONFIRM_TOOLS


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_led_state",
            "description": "Sprawdza stan wbudowanej diody LED.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "turn_led_on",
            "description": "Włącza wbudowaną diodę LED.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "turn_led_off",
            "description": "Wyłącza wbudowaną diodę LED.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_digital_output",
            "description": "Ustawia wybrany GPIO na stan wysoki albo niski, opcjonalnie na ograniczony czas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pin": {
                        "type": "integer",
                        "enum": OUTPUT_PINS,
                        "description": "Dozwolony numer GPIO wyjścia.",
                    },
                    "state": {
                        "type": "string",
                        "enum": ["high", "low"],
                    },
                    "duration_seconds": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 3600,
                        "description": "Opcjonalny czas działania; po nim GPIO wraca do stanu niskiego.",
                    },
                },
                "required": ["pin", "state"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_digital_input",
            "description": "Odczytuje stan cyfrowy przycisku lub innego wejścia GPIO.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pin": {
                        "type": "integer",
                        "enum": INPUT_PINS,
                        "description": "Dozwolony numer GPIO wejścia.",
                    },
                },
                "required": ["pin"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_analog_input",
            "description": "Odczytuje surową wartość analogową 0-4095 z wejścia ADC1.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pin": {
                        "type": "integer",
                        "enum": ANALOG_INPUT_PINS,
                        "description": "Dozwolony numer GPIO wejścia ADC1.",
                    },
                },
                "required": ["pin"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_pwm_output",
            "description": "Ustawia PWM 0-255 na GPIO, opcjonalnie na ograniczony czas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pin": {
                        "type": "integer",
                        "enum": OUTPUT_PINS,
                        "description": "Dozwolony numer GPIO wyjścia PWM.",
                    },
                    "duty": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 255,
                    },
                    "duration_seconds": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 3600,
                        "description": "Opcjonalny czas działania; po nim PWM wraca do 0.",
                    },
                },
                "required": ["pin", "duty"],
                "additionalProperties": False,
            },
        },
    },
]


def runtime_tool(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": object_schema(properties or {}, required or []),
    }}


TOOLS.extend([
    runtime_tool("get_device_info", "Odczytuje identyfikator, wersje protokolu i mozliwosci ESP32. Uzyj przed programowaniem."),
    runtime_tool("list_programs", "Lista zapisanych programow i ich aktualny stan."),
    runtime_tool("save_program", "Waliduje i zapisuje program w pamieci ESP32. Nie uruchamia go. Zatrzymaj program przed nadpisaniem.",
                 {"program": PROGRAM_SCHEMA}, ["program"]),
])
for name, description in {
    "get_program": "Pobiera definicje zapisanego programu i jego stan.",
    "get_program_status": "Odczytuje stan programu, ostatnie odczyty wejsc i bledy wykonania.",
    "start_program": "Uruchamia zapisany program. Dzialajacego programu nie restartuje.",
    "stop_program": "Zatrzymuje program i ustawia jego wyjscia na LOW, zwalnia PWM.",
    "delete_program": "Usuwa zatrzymany program z pamieci trwalej ESP32.",
}.items():
    TOOLS.append(runtime_tool(name, description,
                             {"name": PROGRAM_SCHEMA["properties"]["name"]}, ["name"]))

def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


BUS = {
    "sda_pin": integer(0, 33), "scl_pin": integer(0, 33), "address": integer(8, 119),
    "frequency_hz": integer(10000, 1000000),
}
TOOLS.extend([
    runtime_tool("i2c_read", "Czyta bajty z rejestru urzadzenia I2C.",
                 {**BUS, "register": integer(0, 255), "length": integer(1, 128)},
                 ["sda_pin", "scl_pin", "address", "register", "length"]),
    runtime_tool("i2c_write", "Zapisuje bajty do rejestru urzadzenia I2C.",
                 {**BUS, "register": integer(0, 255),
                  "data": {"type": "array", "items": integer(0, 255), "minItems": 1, "maxItems": 128}},
                 ["sda_pin", "scl_pin", "address", "register", "data"]),
    runtime_tool("read_bme280_temperature", "Temperatura z czujnika BME280 na I2C.",
                 BUS, ["sda_pin", "scl_pin"]),
    runtime_tool("remember_pin", "Zapamietuje, co uzytkownik podlaczyl do GPIO.",
                 {"pin": integer(0, 39), "label": {"type": "string", "minLength": 1, "maxLength": 80}},
                 ["pin", "label"]),
    runtime_tool("forget_pin", "Usuwa zapamietany opis GPIO.", {"pin": integer(0, 39)}, ["pin"]),
])

TOOL_SCHEMAS = {tool["function"]["name"]: tool["function"]["parameters"] for tool in TOOLS}


def execute_tool(name, arguments):
    if name not in TOOL_FUNCTIONS:
        return {"success": False, "error": f"Nieznane narzędzie: {name}"}

    errors = list(Draft202012Validator(TOOL_SCHEMAS[name]).iter_errors(arguments))
    if errors:
        return {"success": False, "error": errors[0].message}
    return TOOL_FUNCTIONS[name](**arguments)
