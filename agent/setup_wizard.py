"""First run in the terminal: flash the board, pick a model, choose how to connect."""
import getpass
import json
import subprocess
import sys
import time
from pathlib import Path

from dotenv import dotenv_values

from config import ENV_FILE
from serial_transport import SerialLink, find_ports

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_DIR = ROOT / "firmware"
# Separate parts, so that reflashing keeps the settings and programs stored between them.
FIRMWARE_PARTS = (("0x1000", "bootloader.bin"), ("0x8000", "partitions.bin"), ("0x10000", "app.bin"))
PROVIDERS = ("openrouter", "openai", "ollama", "custom")


def flash_firmware(port, directory=FIRMWARE_DIR):
    command = [sys.executable, "-m", "esptool", "--chip", "esp32", "--port", port,
               "--baud", "460800", "write_flash"]
    for address, name in FIRMWARE_PARTS:
        command += [address, str(directory / name)]
    subprocess.run(command, check=True)


def wait_for_mqtt(link, timeout=120, pause=2):
    """True only if the board connected while still running the new configuration."""
    deadline = time.monotonic() + timeout
    time.sleep(pause)
    while time.monotonic() < deadline:
        info = link.info()
        if not info.get("pending"):
            return False  # rolled back to the previous configuration
        if info.get("mqtt_connected"):
            return True
        time.sleep(pause)
    return False


def write_env(path, values):
    path.write_text("".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n"
                            for key, value in values.items() if value is not None),
                    encoding="utf-8")
    path.chmod(0o600)


def run_setup(ask=input, secret=getpass.getpass, out=print, env_path=ENV_FILE,
              ports=find_ports, link_factory=SerialLink, flash=flash_firmware,
              firmware_dir=FIRMWARE_DIR):
    values = dict(dotenv_values(env_path)) if env_path.exists() else {}

    def prompt(label, key, default="", hidden=False):
        current = values.get(key) or default
        hint = " [Enter = bez zmian]" if hidden and current else f" [{current}]" if current else ""
        entered = (secret if hidden else ask)(f"{label}{hint}: ").strip()
        values[key] = entered or current
        return values[key]

    found = ports()
    if not found:
        out("Nie widzę ESP32. Podłącz je kablem USB z transmisją danych i uruchom ponownie.")
        return False
    port = found[0]
    if len(found) > 1:
        for number, name in enumerate(found, 1):
            out(f"  {number}) {name}")
        choice = ask("Który port? [1]: ").strip() or "1"
        if not choice.isdigit() or not 1 <= int(choice) <= len(found):
            out("Niepoprawny wybór.")
            return False
        port = found[int(choice) - 1]
    out(f"✓ wykryto płytkę na {port}")

    if all((firmware_dir / name).is_file() for _, name in FIRMWARE_PARTS):
        if ask("Wgrać firmware? [T/n]: ").strip().lower() != "n":
            flash(port, firmware_dir)
            out("✓ firmware wgrany")
    else:
        out("Brak gotowego firmware w firmware/ (zbuduj: python tools/build_firmware.py). "
            "Zakładam, że płytka ma już aktualny.")

    link = link_factory(port)
    try:
        info = link.info()
        out(f"✓ urządzenie {info['device_id']}")
        if prompt("Dostawca modelu (openrouter/openai/ollama/custom)", "LLM_PROVIDER",
                  "openrouter") not in PROVIDERS:
            out("Nieznany dostawca.")
            return False
        if not prompt("Model obsługujący narzędzia", "LLM_MODEL"):
            out("Model jest wymagany.")
            return False
        prompt("Klucz API (pusty dla lokalnego modelu)", "LLM_API_KEY", hidden=True)
        if values["LLM_PROVIDER"] == "custom":
            prompt("Adres API", "LLM_BASE_URL")

        out("Połączenie: 1) tylko kabel USB  2) Wi-Fi i broker MQTT")
        current = "2" if values.get("ESP32_TRANSPORT") == "mqtt" else "1"
        choice = ask(f"Wybór [{current}]: ").strip() or current
        if choice not in ("1", "2"):
            out("Niepoprawny wybór.")
            return False
        values["ESP32_TRANSPORT"] = "usb" if choice == "1" else "mqtt"
        values["MQTT_DEVICE_ID"] = info["device_id"]
        values["ESP32_SERIAL_PORT"] = port if len(found) > 1 else None

        if choice == "2":
            ssid = ask("Nazwa sieci Wi-Fi (2,4 GHz): ")
            wifi_password = secret("Hasło Wi-Fi: ")
            out("Broker musi mieć certyfikat z publicznego urzędu (np. EMQX Cloud, HiveMQ Cloud).")
            host = prompt("Host brokera MQTT TLS", "MQTT_HOST")
            port_text = prompt("Port MQTT TLS", "MQTT_PORT", "8883")
            if not ssid or not host or not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
                out("Wymagane są sieć, host i poprawny port.")
                return False
            user = prompt("Użytkownik MQTT", "MQTT_USERNAME")
            password = prompt("Hasło MQTT", "MQTT_PASSWORD", hidden=True)
            link.configure({"wifi_ssid": ssid, "wifi_password": wifi_password, "mqtt_host": host,
                            "mqtt_port": int(port_text), "mqtt_user": user, "mqtt_pass": password})
            out("Płytka sprawdza połączenie (do 2 minut)…")
            if not wait_for_mqtt(link):
                out("✗ Nie udało się połączyć. Sprawdź dane i uruchom: esp32-agent --setup")
                return False
            out("✓ Wi-Fi i MQTT działają")
    finally:
        link.close()

    write_env(env_path, values)
    out("✓ konfiguracja zapisana")
    return True
