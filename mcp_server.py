"""MCP server exposing the existing ESP32 harness tools.

Run locally with:
    .venv/bin/python mcp_server.py

The server uses stdio transport so MCP clients can start it as a subprocess.
"""

import sys
from pathlib import Path

# The existing harness modules use top-level imports from the agent directory.
sys.path.insert(0, str(Path(__file__).resolve().parent / "agent"))

from mcp.server.fastmcp import FastMCP

from esp32_tools import (
    get_device_info as _get_device_info,
    get_led_state as _get_led_state,
    i2c_read as _i2c_read,
    i2c_write as _i2c_write,
    read_analog_input as _read_analog_input,
    read_bme280_temperature as _read_bme280_temperature,
    read_digital_input as _read_digital_input,
    set_digital_output as _set_digital_output,
    set_pwm_output as _set_pwm_output,
    turn_led_off as _turn_led_off,
    turn_led_on as _turn_led_on,
)


mcp = FastMCP(
    "ESP32 Agent",
    instructions=(
        "Use the ESP32 tools to inspect or control the configured device. "
        "Ask for confirmation before changing physical outputs."
    ),
)


@mcp.tool()
def get_device_info() -> dict:
    """Return firmware version, device capabilities, pins, and limits."""
    return _get_device_info()


@mcp.tool()
def get_led_state() -> dict:
    """Return the current built-in LED state."""
    return _get_led_state()


@mcp.tool()
def turn_led_on() -> dict:
    """Turn the built-in LED on."""
    return _turn_led_on()


@mcp.tool()
def turn_led_off() -> dict:
    """Turn the built-in LED off."""
    return _turn_led_off()


@mcp.tool()
def set_digital_output(
    pin: int,
    state: bool,
    duration_seconds: float | None = None,
) -> dict:
    """Set an output GPIO high or low, optionally for a limited duration."""
    if pin not in {2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33}:
        raise ValueError(f"GPIO {pin} is not an allowed output pin")
    if duration_seconds is not None and not 0 < duration_seconds <= 3600:
        raise ValueError("duration_seconds must be between 0 and 3600")
    return _set_digital_output(pin, state, duration_seconds)


@mcp.tool()
def read_digital_input(pin: int) -> dict:
    """Read a digital input GPIO."""
    if pin not in {32, 33, 34, 35, 36, 39}:
        raise ValueError(f"GPIO {pin} is not an allowed input pin")
    return _read_digital_input(pin)


@mcp.tool()
def read_analog_input(pin: int) -> dict:
    """Read a raw ADC value from an ADC1 GPIO."""
    if pin not in {32, 33, 34, 35, 36, 39}:
        raise ValueError(f"GPIO {pin} is not an allowed ADC1 pin")
    return _read_analog_input(pin)


@mcp.tool()
def set_pwm_output(
    pin: int,
    duty: int,
    duration_seconds: float | None = None,
) -> dict:
    """Set PWM duty from 0 to 255, optionally for a limited duration."""
    if pin not in {2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33}:
        raise ValueError(f"GPIO {pin} is not an allowed output pin")
    if not 0 <= duty <= 255:
        raise ValueError("duty must be between 0 and 255")
    if duration_seconds is not None and not 0 < duration_seconds <= 3600:
        raise ValueError("duration_seconds must be between 0 and 3600")
    return _set_pwm_output(pin, duty, duration_seconds)


@mcp.tool()
def read_bme280_temperature(
    sda_pin: int,
    scl_pin: int,
    address: int = 0x76,
    frequency_hz: int = 100000,
) -> dict:
    """Read compensated temperature from a BME280 on the selected I2C bus."""
    _validate_i2c_config(sda_pin, scl_pin, address, 0, frequency_hz)
    return _read_bme280_temperature(sda_pin, scl_pin, address, frequency_hz)


@mcp.tool()
def i2c_write(
    sda_pin: int,
    scl_pin: int,
    address: int,
    register: int,
    data: list[int],
    frequency_hz: int = 100000,
) -> dict:
    """Write bytes to an I2C register using the user-selected SDA and SCL pins."""
    _validate_i2c_config(sda_pin, scl_pin, address, register, frequency_hz)
    if not data or len(data) > 128 or any(not 0 <= byte <= 255 for byte in data):
        raise ValueError("data must contain 1 to 128 bytes in range 0..255")
    return _i2c_write(sda_pin, scl_pin, address, register, data, frequency_hz)


@mcp.tool()
def i2c_read(
    sda_pin: int,
    scl_pin: int,
    address: int,
    register: int,
    length: int,
    frequency_hz: int = 100000,
) -> dict:
    """Read bytes from an I2C register using the user-selected SDA and SCL pins."""
    _validate_i2c_config(sda_pin, scl_pin, address, register, frequency_hz)
    if not 1 <= length <= 128:
        raise ValueError("length must be between 1 and 128")
    return _i2c_read(sda_pin, scl_pin, address, register, length, frequency_hz)


def _validate_i2c_config(sda_pin, scl_pin, address, register, frequency_hz):
    valid_pin = lambda pin: 0 <= pin <= 33 and not 6 <= pin <= 11
    if not valid_pin(sda_pin) or not valid_pin(scl_pin) or sda_pin == scl_pin:
        raise ValueError("SDA/SCL must be different usable GPIO pins")
    if not 0x08 <= address <= 0x77:
        raise ValueError("address must be a 7-bit I2C address from 0x08 to 0x77")
    if not 0 <= register <= 0xFF:
        raise ValueError("register must be between 0 and 255")
    if not 10000 <= frequency_hz <= 1000000:
        raise ValueError("frequency_hz must be between 10000 and 1000000")


if __name__ == "__main__":
    mcp.run()
