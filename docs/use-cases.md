# ESP32 Agent — przypadki użycia i katalog funkcjonalności

Ten dokument opisuje aktualny kontrakt systemu: użytkownik → agent AI/MCP → Python → MQTT/TLS → firmware ESP32. Obejmuje wszystkie akcje dostępne w bieżącym firmware i narzędziach agenta. Nie oznacza funkcji, których nie ma jeszcze w implementacji.

## 1. Role i kanały dostępu

| Rola | Kanał | Zakres |
|---|---|---|
| Użytkownik/operator | CLI, Gradio, MCP client | Pyta agenta o odczyt, diagnostykę i sterowanie |
| Agent AI | `agent/tool_registry.py`, MCP | Dobiera narzędzia, waliduje argumenty i interpretuje wynik |
| Tracker | FastAPI + MQTT listener | Rejestruje urządzenia, heartbeat i historię komend |
| Firmware ESP32 | MQTT/TLS + NVS | Wykonuje komendy, programy i raportuje wynik |
| Administrator urządzenia | SoftAP provisioning | Ustawia Wi‑Fi i MQTT przy pierwszym uruchomieniu |

Operacje zmieniające stan fizyczny powinny wymagać potwierdzenia użytkownika. Odczyty można wykonywać bez potwierdzenia, jeśli użytkownik ma dostęp do urządzenia.

## 2. Warunki wstępne

1. ESP32 ma wgrany firmware protokołu 2.
2. Urządzenie ma zasilanie i połączenie Wi‑Fi.
3. Broker MQTT działa przez TLS, a firmware ma właściwy certyfikat CA.
4. Agent ma skonfigurowane `MQTT_HOST`, `MQTT_PORT`, poświadczenia i `MQTT_DEVICE_ID`.
5. Agent AI obsługuje tool calling albo klient MCP jest podłączony do `mcp_server.py`.
6. Dla trackera opcjonalnie ustawiono `TRACKER_URL`; dla listenera trackera ustawiono `TRACKER_MQTT_*`.

## 3. Scenariusze uruchomienia

### UC-01 — pierwsze uruchomienie przez provisioning

**Cel:** skonfigurować urządzenie bez kompilowania firmware z danymi klienta.

1. Wgraj firmware przez USB.
2. ESP32 tworzy sieć `ESP32-Agent-{device_id}`, gdy:
   - nie ma konfiguracji (SSID to `TWOJA_SIEC_WIFI` i NVS jest puste),
   - przez 30 s nie może połączyć się z zapisanym Wi‑Fi (tylko gdy ustawiono `PROVISIONING_AP_PASSWORD`; bez hasła ponawia połączenie),
   - przytrzymasz przycisk BOOT przez 3 s podczas działania i go puścisz.

   Sieć jest otwarta, chyba że w `secrets.h` ustawiono `PROVISIONING_AP_PASSWORD`. W dwóch ostatnich przypadkach portal po 10 minutach zamyka się restartem i urządzenie wraca do zapisanej konfiguracji. Nie przytrzymuj BOOT przy włączaniu zasilania, bo ESP32 wejdzie w tryb wgrywania.
3. Połącz telefon/laptop z AP.
4. Otwórz `http://192.168.4.1`.
5. Wpisz SSID/hasło Wi‑Fi i host/port/użytkownika/hasło MQTT.
6. Formularz waliduje wymagane pola i port.
7. ESP32 zapisuje poprzednią konfigurację jako backup i nową jako `pending` w NVS.
8. Po restarcie testuje Wi‑Fi, NTP i MQTT.
9. Po sukcesie usuwa marker pending. Po timeoutcie przywraca backup.

**Oczekiwany rezultat:** urządzenie przechodzi do normalnego trybu MQTT.

### UC-02 — konfiguracja developerska przez `secrets.h`

Używane tylko lokalnie, gdy firmware ma być jednorazowo skompilowany z danymi. Plik `include/secrets.h` nie może być commitowany ani publikowany.

### UC-03 — konfiguracja agenta

```sh
python configure.py
python esp32_agent.py --doctor
```

`--doctor` powinien wykryć brak hosta MQTT, brak modelu/klucza AI oraz podstawowe błędy środowiska przed próbą sterowania.

## 4. Odczyt urządzenia i diagnostyka

### UC-10 — sprawdzenie możliwości

Przykład polecenia użytkownika: `Pokaż informacje o ESP32 i dostępne GPIO.`

Wywołanie agenta: `get_device_info`.

Wynik obejmuje `device_id`, wersję protokołu/runtime, listę GPIO wejściowych/wyjściowych, limity programów, limit kroków, limit reguł i interwał pollingu.

### UC-11 — sprawdzenie LED

- `get_led_state` — odczyt stanu wbudowanej LED.
- `turn_led_on` — włączenie LED.
- `turn_led_off` — wyłączenie LED.

`turn_led_on` i `turn_led_off` są operacjami fizycznymi i wymagają potwierdzenia w interfejsie agenta.

### UC-12 — odczyt wejścia cyfrowego

Przykład: `Sprawdź stan przycisku na GPIO 34.`

Wywołanie: `read_digital_input(pin=34)`.

Dozwolone GPIO: `32, 33, 34, 35, 36, 39`.

### UC-13 — odczyt analogowy

Przykład: `Odczytaj potencjometr na GPIO 34.`

Wywołanie: `read_analog_input(pin=34)`.

Wynik to surowa wartość ADC1 w zakresie zależnym od firmware, typowo `0–4095`.

### UC-14 — skanowanie/odczyt I²C

Niski poziom:

```text
 i2c_read(sda_pin, scl_pin, address, register, length, frequency_hz)
 i2c_write(sda_pin, scl_pin, address, register, data, frequency_hz)
```

Walidacja: SDA/SCL muszą być różne i dozwolone, adres `0x08–0x77`, częstotliwość `10 kHz–1 MHz`, transfer maksymalnie 128 bajtów.

### UC-15 — odczyt temperatury BME280

Przykład: `Odczytaj temperaturę z BME280 na SDA 25, SCL 26, adres 0x76.`

Wywołanie: `read_bme280_temperature(sda_pin=25, scl_pin=26, address=0x76)`.

Agent sprawdza chip ID `0x60`, pobiera kalibrację, odczytuje surową temperaturę i zwraca skompensowaną wartość w °C.

## 5. Sterowanie GPIO i PWM

### UC-20 — wyjście cyfrowe

Przykłady:

- `Włącz przekaźnik na GPIO 25.` → `set_digital_output(pin=25, state=true)`
- `Włącz GPIO 25 na 5 sekund.` → `set_digital_output(pin=25, state=true, duration_seconds=5)`

Stan trwały pozostaje do kolejnej komendy/restartu zgodnie z firmware. Czas jest ograniczony do 1 godziny.

### UC-21 — PWM

Przykład: `Ustaw jasność LED na GPIO 26 na 50%.`

Agent mapuje żądanie na `set_pwm_output(pin=26, duty=128)`. Zakres duty: `0–255`; opcjonalny czas: `1–3600 s`.

### UC-22 — odmowa niebezpiecznego GPIO

Dla GPIO spoza listy agent zwraca błąd walidacji i nie wysyła MQTT. To samo dotyczy PWM poza zakresem, czasu ujemnego i zajęcia pinu przez aktywny program.

## 6. Programy automatyzacji

Program jest JSON-em zapisanym w NVS ESP32. Nie wymaga ponownego flashowania firmware.

### UC-30 — zapis programu

Przykład:

```text
Zapisz program blink: GPIO 25 HIGH, czekaj 500 ms, GPIO 25 LOW, czekaj 500 ms.
```

Wywołanie: `save_program(program)`.

Warunki: nazwa programu, maksymalnie 3072 bajty JSON, 32 kroki, 8 reguł, maksymalnie 4 programy. Program jest walidowany przed wysłaniem.

### UC-31 — lista programów

`list_programs` zwraca programy, status running/stopped, autostart, iteracje i ewentualny błąd.

### UC-32 — pobranie definicji

`get_program(name)` zwraca zapisany JSON i status programu.

### UC-33 — uruchomienie programu

`start_program(name)` uruchamia program. Aktywny program nie jest restartowany automatycznie.

### UC-34 — status programu

`get_program_status(name)` zwraca bieżący krok, iteracje, status reguł wejściowych i błędy wykonania.

### UC-35 — zatrzymanie programu

`stop_program(name)` zatrzymuje program, ustawia jego wyjścia LOW i zwalnia PWM. Wymaga potwierdzenia, jeśli program steruje urządzeniem fizycznym.

### UC-36 — usunięcie programu

`delete_program(name)` usuwa program tylko wtedy, gdy jest zatrzymany.

### UC-37 — reguły wejściowe

Obsługiwane są reguły poziomu i zbocza narastającego, np.:

- GPIO 34 HIGH → GPIO 25 HIGH przez 5 s,
- ADC GPIO 34 > 2000 → PWM 128,
- w przeciwnym razie PWM 0.

Firmware wykonuje reguły lokalnie po utracie komputera/chatu, jeśli ESP32 ma zasilanie.

## 7. Tracker i historia

### UC-40 — rejestracja urządzenia

`POST /api/devices` rejestruje `device_id`, nazwę, opis i lokalizację/opis.

### UC-41 — status online/offline

Firmware publikuje `devices/{device_id}/heartbeat` po MQTT. Tracker pokazuje `online`; po 90 sekundach bez heartbeat status przechodzi na `offline`.

### UC-42 — historia komend

Agent przy ustawionym `TRACKER_URL` zapisuje komendę przed wysłaniem i odpowiedź po wykonaniu. Historia zawiera `command_id`, akcję, parametry, status i czasy.

Endpointy:

- `POST /api/devices/{device_id}/commands`
- `POST /api/devices/{device_id}/commands/{command_id}/response`
- `GET /api/devices/{device_id}/commands`

### UC-43 — panel

`GET /dashboard` pokazuje listę urządzeń, status, ostatni heartbeat, RSSI i firmware.

## 8. MCP

Klient MCP uruchamia:

```sh
.venv/bin/python mcp_server.py
```

Aktualne narzędzia MCP:

```text
get_device_info
get_led_state
turn_led_on
turn_led_off
set_digital_output
read_digital_input
read_analog_input
set_pwm_output
i2c_read
i2c_write
read_bme280_temperature
list_programs
get_program
get_program_status
save_program
start_program
stop_program
delete_program
list_pins
remember_pin
forget_pin
```

MCP jest adapterem do istniejącego agenta Python. Nie łączy się bezpośrednio z ESP32.

## 9. Błędy i oczekiwane zachowanie

| Sytuacja | Zachowanie |
|---|---|
| Brak MQTT_HOST | agent zwraca błąd konfiguracji przed połączeniem |
| Timeout odpowiedzi MQTT | agent zwraca timeout; nie udaje sukcesu |
| Nieznane GPIO | walidacja odrzuca komendę |
| Nieprawidłowy program | JSON nie jest wysyłany |
| Program aktywnie zajmuje pin | I²C/GPIO zwraca konflikt |
| Nieznany program | firmware zwraca błąd |
| Nieudany provisioning Wi‑Fi | po timeoutcie rollback do backupu |
| Nieudany provisioning MQTT | po timeoutcie rollback do backupu |
| Tracker niedostępny | sterowanie MQTT działa dalej; audyt jest oznaczony jako niedostępny |
| ESP32 offline | odczyt/sterowanie zwraca timeout, program lokalny może nadal działać |

## 10. Reguły bezpieczeństwa agenta

1. Przed zmianą wyjścia lub uruchomieniem programu agent jasno opisuje plan i prosi o potwierdzenie.
2. Nie wykonuje komendy na nieznanym urządzeniu.
3. Nie zgaduje GPIO, adresu I²C ani parametrów programu.
4. Nie raportuje sukcesu bez odpowiedzi ESP32.
5. Nie drukuje haseł Wi‑Fi, MQTT, kluczy API ani certyfikatów.
6. Przy błędzie urządzenia pokazuje błąd z firmware i proponuje bezpieczną diagnostykę.

## 11. Granice obecnego MVP

Poza bieżącym zakresem pozostają: fizyczny test provisioning na urządzeniu, domyślne hasło SoftAP, pełne konta użytkowników, role i multi-tenancy, rotacja poświadczeń, podpisywanie obrazów OTA, certyfikat klienta per ESP32, rate limiting i produkcyjny audyt administracyjny.
