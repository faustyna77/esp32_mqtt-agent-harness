"""Interactive first-run configuration for a downloaded checkout."""
import argparse
import getpass
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def ask(label, default="", secret=False):
    prompt = f"{label}" + (f" [{default}]" if default and not secret else "") + ": "
    return (getpass.getpass(prompt) if secret else input(prompt)).strip() or default


def firmware_header(values, ssid, password, certificate):
    fields = {
        "WIFI_SSID": ssid, "WIFI_PASSWORD": password,
        "MQTT_HOST": values["MQTT_HOST"], "MQTT_USER": values["MQTT_USERNAME"],
        "MQTT_PASS": values["MQTT_PASSWORD"], "ROOT_CA": certificate,
    }
    text = "#pragma once\n\n#define ESP32_DEVICE_ID " + json.dumps(values["MQTT_DEVICE_ID"]) + "\n"
    text += f"static const int MQTT_PORT = {int(values['MQTT_PORT'])};\n"
    for name, value in fields.items():
        text += f"static const char {name}[] = {json.dumps(value, ensure_ascii=True)};\n"
    return text


def main():
    parser = argparse.ArgumentParser(description="Konfiguracja ESP32 Agent Harness")
    parser.add_argument("--firmware", action="store_true", help="Utwórz także konfigurację do pierwszego wgrania firmware")
    args = parser.parse_args()
    env_path = ROOT / "agent" / ".env"
    header_path = ROOT / "include" / "secrets.h"
    if env_path.exists() or (args.firmware and header_path.exists()):
        parser.error("Konfiguracja już istnieje. Edytuj agent/.env i include/secrets.h bezpośrednio.")
    values = {}
    values["LLM_PROVIDER"] = ask("Dostawca: openrouter/openai/ollama/custom", "openrouter")
    if values["LLM_PROVIDER"] not in {"openrouter", "openai", "ollama", "custom"}:
        parser.error("Nieznany dostawca modelu")
    values["LLM_MODEL"] = ask("Identyfikator modelu obsługującego narzędzia")
    values["LLM_API_KEY"] = ask("Klucz API (pusty dla lokalnego modelu)", secret=True)
    values["LLM_BASE_URL"] = ask("Adres API (pusty = domyślny dostawcy)")
    values["MQTT_HOST"] = ask("Host brokera MQTT TLS")
    values["MQTT_PORT"] = ask("Port MQTT TLS", "8883")
    values["MQTT_USERNAME"] = ask("Użytkownik MQTT")
    values["MQTT_PASSWORD"] = ask("Hasło MQTT", secret=True)
    values["MQTT_DEVICE_ID"] = ask("Identyfikator ESP32", "esp32-001")
    if not values["LLM_MODEL"] or not values["MQTT_HOST"]:
        parser.error("Model i host MQTT są wymagane")
    if not values["MQTT_PORT"].isdigit() or not 1 <= int(values["MQTT_PORT"]) <= 65535:
        parser.error("Niepoprawny port MQTT")
    if any(c in values["MQTT_DEVICE_ID"] for c in "/+#") or not values["MQTT_DEVICE_ID"]:
        parser.error("Niepoprawny identyfikator urządzenia")
    header = None
    if args.firmware:
        ssid = ask("SSID Wi-Fi")
        password = ask("Hasło Wi-Fi", secret=True)
        certificate = Path(ask("Ścieżka do certyfikatu CA brokera PEM")).expanduser().read_text()
        if "-----BEGIN CERTIFICATE-----" not in certificate or not ssid:
            parser.error("Wymagane SSID i certyfikat PEM")
        header = firmware_header(values, ssid, password, certificate)
    env_path.write_text("".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items()), encoding="utf-8")
    env_path.chmod(0o600)
    if header:
        header_path.write_text(header, encoding="utf-8")
        header_path.chmod(0o600)
    print("Zapisano konfigurację. Uruchom: python esp32_agent.py --doctor")


if __name__ == "__main__":
    main()
