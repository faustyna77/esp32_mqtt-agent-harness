
from mqtt_client import send_command
from program_schema import validate_program

OUTPUT_PINS = [2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33]
INPUT_PINS = [32, 33, 34, 35, 36, 39]
ANALOG_INPUT_PINS = [32, 33, 34, 35, 36, 39]


def get_led_state():
    return send_command("get_led_state")


def get_device_info():
    return send_command("get_device_info")


def save_program(program):
    validate_program(program)
    return send_command("save_program", program=program)


def list_programs():
    return send_command("list_programs")


def get_program(name):
    return send_command("get_program", name=name)


def get_program_status(name):
    return send_command("get_program_status", name=name)


def start_program(name):
    return send_command("start_program", name=name)


def stop_program(name):
    return send_command("stop_program", name=name)


def delete_program(name):
    return send_command("delete_program", name=name)


def turn_led_on():
    return send_command("led_on")


def turn_led_off():
    return send_command("led_off")


def set_digital_output(pin, state, duration_seconds=None):
    return send_command(
        "digital_write",
        pin=pin,
        state=state,
        duration_seconds=duration_seconds,
    )


def read_digital_input(pin):
    return send_command("digital_read", pin=pin)


def read_analog_input(pin):
    return send_command("analog_read", pin=pin)


def set_pwm_output(pin, duty, duration_seconds=None):
    return send_command(
        "pwm_write",
        pin=pin,
        duty=duty,
        duration_seconds=duration_seconds,
    )


def i2c_write(sda_pin, scl_pin, address, register, data, frequency_hz=100000):
    return send_command(
        "i2c_write",
        sda_pin=sda_pin,
        scl_pin=scl_pin,
        address=address,
        register=register,
        data=data,
        frequency_hz=frequency_hz,
    )


def i2c_read(sda_pin, scl_pin, address, register, length, frequency_hz=100000):
    return send_command(
        "i2c_read",
        sda_pin=sda_pin,
        scl_pin=scl_pin,
        address=address,
        register=register,
        length=length,
        frequency_hz=frequency_hz,
    )


def read_bme280_temperature(sda_pin, scl_pin, address=0x76, frequency_hz=100000):
    """Read and compensate BME280 temperature using user-selected I2C pins."""
    chip = i2c_read(sda_pin, scl_pin, address, 0xD0, 1, frequency_hz)
    calibration = i2c_read(sda_pin, scl_pin, address, 0x88, 6, frequency_hz)
    raw = i2c_read(sda_pin, scl_pin, address, 0xFA, 3, frequency_hz)
    for result in (chip, calibration, raw):
        if not result.get("success"):
            raise RuntimeError(result.get("error", "BME280 I2C read failed"))
    if chip["data"] != [0x60]:
        raise ValueError(f"Expected BME280 chip id 0x60, got {chip['data']}")

    coefficients = calibration["data"]
    raw_temperature = raw["data"]
    if len(coefficients) != 6 or len(raw_temperature) != 3:
        raise ValueError("BME280 returned an invalid temperature payload")
    dig_t1 = coefficients[0] | (coefficients[1] << 8)
    dig_t2 = int.from_bytes(bytes(coefficients[2:4]), "little", signed=True)
    dig_t3 = int.from_bytes(bytes(coefficients[4:6]), "little", signed=True)
    adc_t = (raw_temperature[0] << 12) | (raw_temperature[1] << 4) | (raw_temperature[2] >> 4)
    var1 = (((adc_t >> 3) - (dig_t1 << 1)) * dig_t2) >> 11
    var2 = (((((adc_t >> 4) - dig_t1) * ((adc_t >> 4) - dig_t1)) >> 12) * dig_t3) >> 14
    temperature_c = ((var1 + var2) * 5 + 128) >> 8
    return {"success": True, "sensor": "bme280", "temperature_c": temperature_c / 100}
