# ESP32 Agent Harness

Programowanie wejść, wyjść i automatyzacji ESP32 językiem naturalnym — przez
terminal lub aplikację webową, z wybranym modelem AI. Projekt open source,
licencja **Apache 2.0**.

Firmware wykonawczy jest napisany w **C**, w jednym pliku **`src/main.c`**,
na **ESP-IDF 6.1 / FreeRTOS**, dla **ESP32 DOIT DevKit V1**. Wgrywasz go raz.
Kolejne programy to reguły i sekwencje JSON przesyłane przez MQTT/TLS.
ESP32 wykonuje je samodzielnie, również po zamknięciu czatu i utracie sieci.

```text
Polecenie użytkownika → model AI → narzędzia harnessu → MQTT → runtime C na ESP32
                            ↑                         ← stan / wyniki / błędy
```

## Pierwsze uruchomienie (kreator w terminalu)

Podłącz ESP32 kablem USB i uruchom:

```sh
python esp32_agent.py          # przy braku konfiguracji startuje kreator
python esp32_agent.py --setup  # zmiana modelu, sieci lub brokera
```

Kreator wykrywa port, wgrywa gotowy firmware z katalogu `firmware/`, pyta o model AI
i sposób połączenia:

- **USB** – bez Wi-Fi i brokera; płytka musi być podłączona kablem,
- **Wi-Fi + MQTT** – dane trafiają do płytki przez USB. Broker musi mieć certyfikat
  z publicznego urzędu; dla własnego CA zbuduj firmware z `include/secrets.h`.

Firmware dla kreatora buduje `python tools/build_firmware.py`. Jest to jeden obraz
dla wszystkich płytek, a identyfikator (`esp32-a1b2c3`) powstaje z adresu MAC.
Otwarcie portu USB może zrestartować płytkę, dlatego każde nowe uruchomienie agenta
lub `--prompt` może przerwać czasowe wyjścia i programy bez `autostart`.

## Instalacja deweloperska (ręczna)

Potrzebne są: Python 3.10+, ESP32, Wi-Fi i broker MQTT obsługujący TLS.
Model musi obsługiwać wywoływanie narzędzi (tool calling).

W katalogu rozpakowanego projektu:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python configure.py --firmware
```

Windows PowerShell: środowisko aktywujesz przez `.venv\Scripts\Activate.ps1`.
Kreator pyta o model, klucz API, broker, identyfikator urządzenia, Wi-Fi
i plik PEM certyfikatu CA brokera. Tworzy `agent/.env` i `include/secrets.h`.
Gdy te pliki już istnieją, edytuj je bezpośrednio. Ich szablony to
`agent/.env.example` oraz `include/secrets.example.h`.

Jednorazowo zbuduj i wgraj firmware:

```sh
pio run --target upload
pio device monitor --baud 115200
```

Urządzenie łączy się z Wi-Fi, synchronizuje czas NTP i uruchamia MQTT/TLS.
Monitor zamknij przez Ctrl+C. Sprawdź połączenie i uruchom agenta:

```sh
python esp32_agent.py --doctor
python esp32_agent.py
```

Przykłady poleceń:

- „Migaj diodą na GPIO 2 co pół sekundy, również po restarcie”.
- „Gdy GPIO 34 przejdzie z 0 na 1, włącz GPIO 25 na pięć sekund”.
- „Gdy ADC na GPIO 34 przekroczy 2000, ustaw PWM 128 na GPIO 26; w przeciwnym razie 0”.
- „Pokaż zapisane programy i ostatnie odczyty wejść”.
- „Zatrzymaj program blink”.

Firmware obsługujący protokół 2 jest wymagany do programów. Starszą wersję
firmware trzeba zaktualizować jednorazowo; późniejsze zmiany reguł nie wymagają USB.

Model korzystania i pełny katalog scenariuszy znajduje się w
[`docs/use-cases.md`](docs/use-cases.md). Dokument rozdziela funkcje dostępne przez
CLI/Gradio, MCP, tracker i firmware oraz opisuje błędy i wymagane potwierdzenia.

## Tracker API (MVP)

Pierwszy etap trackera znajduje się w `tracker/`. To osobny backend FastAPI z
bazą SQLite, niezależny od Gradio i MCP.

Uruchomienie lokalne:

```sh
.venv/bin/python -m pip install -r tracker/requirements.txt
TRACKER_DB_PATH=tracker.sqlite3 .venv/bin/python -m tracker.server
```

API działa pod `http://127.0.0.1:8000` i udostępnia:

- `GET /health`
- `GET /api/devices`
- `POST /api/devices`
- `GET /api/devices/{device_id}`
- `POST /api/devices/{device_id}/commands`
- `GET /api/devices/{device_id}/commands`
- `DELETE /api/devices/{device_id}`

Firmware publikuje na `devices/{device_id}/heartbeat` co 30 sekund (pierwszy
heartbeat po około sekundzie od połączenia MQTT). Tracker nasłuchuje heartbeatów
i odpowiedzi na `devices/+/responses`; status zmienia na `online`, a po 90 sekundach
bez heartbeatów na `offline`.

Aby włączyć listener MQTT trackera, ustaw bezpiecznie w środowisku:

```sh
export TRACKER_MQTT_ENABLED=1
export TRACKER_MQTT_HOST=mqtt.example.com
export TRACKER_MQTT_PORT=8883
export TRACKER_MQTT_USERNAME=...
export TRACKER_MQTT_PASSWORD=...
export TRACKER_MQTT_CA_FILE=/path/to/ca.pem
```

Historia komend jest zapisywana w SQLite w tabeli `command_history`; integracja
wysyłająca komendy powinna najpierw użyć `record_command`, a odpowiedź ESP32
z tym samym `command_id` zamyka wpis jako `completed` albo `failed`.

Agent może automatycznie rejestrować komendy i odpowiedzi, gdy ustawisz:

```sh
export TRACKER_URL=http://127.0.0.1:8000
```

Połączenie z trackerem jest opcjonalne; niedostępny tracker nie blokuje sterowania
ESP32 przez MQTT.


Instalacja na macOS/Linux (Python 3.10+):

```sh
curl -fsSL https://raw.githubusercontent.com/faustyna77/esp32_mqtt-agent-harness/master/install.sh | bash
```

`install.sh` pobiera jedno wydanie z GitHub Releases (kod i firmware), sprawdza jego
sumę SHA-256, tworzy osobne środowisko Pythona i polecenie `esp32-agent` w `~/.local/bin`.

### Strona na własnej subdomenie (Vercel)

1. W Vercel zaimportuj to repozytorium. `vercel.json` publikuje `site/` i `install.sh`.
2. W projekcie dodaj subdomenę (Settings → Domains).
3. U dostawcy domeny dodaj rekord CNAME wskazany przez Vercel.

Strona sama pokazuje polecenie instalacji z adresem, pod którym została otwarta.

### Nowe wydanie

Zmień `VERSION` w `install.sh`, potem uruchom `python tools/build_firmware.py`
i `python tools/package_release.py` (wpisuje nową sumę do `install.sh`).
Opublikuj `dist/esp32-agent-harness.zip` w wydaniu o tej samej nazwie i wypchnij `install.sh`.

## MCP server

Projekt udostępnia te same narzędzia ESP32 przez standard MCP. Serwer MCP jest
adapterem: nie zastępuje harnessu ani MQTT, tylko wywołuje funkcje z
`agent/esp32_tools.py`.

Po instalacji zależności uruchom go przez transport `stdio`:

```sh
.venv/bin/python mcp_server.py
```

W kliencie MCP skonfiguruj lokalny serwer, wskazując absolutną ścieżkę do
`mcp_server.py` oraz interpreter z `.venv`, na przykład:

```json
{
  "mcpServers": {
    "esp32-agent": {
      "command": "/ścieżka/do/projektu/.venv/bin/python",
      "args": ["/ścieżka/do/projektu/mcp_server.py"]
    }
  }
}
```

Serwer udostępnia `get_device_info`, `get_led_state`, `turn_led_on`,
`turn_led_off`, `set_digital_output`, `read_digital_input`,
`read_analog_input`, `set_pwm_output`, `i2c_read`, `i2c_write` i
`read_bme280_temperature`, programy na płytce (`list_programs`, `get_program`,
`get_program_status`, `save_program`, `start_program`, `stop_program`,
`delete_program`) oraz pamięć pinów (`list_pins`, `remember_pin`, `forget_pin`),
wspólną z agentem. Narzędzia zmieniające płytkę są oznaczone jako `destructive`,
ale o pytaniu o zgodę decyduje klient MCP. Narzędzia I²C przyjmują `sda_pin`, `scl_pin`,
7-bitowy `address`, numer rejestru oraz dane lub długość odczytu. Narzędzie BME280
wykorzystuje tę samą konfigurację pinów i zwraca skompensowaną temperaturę.
Piny i częstotliwość są walidowane po stronie MCP i firmware; użytkownik może
wybrać inną konfigurację dla każdego urządzenia.
Operacje sterujące wykonują rzeczywiste polecenia MQTT, więc najpierw podłącz testowe
ESP32 i skonfiguruj `agent/.env`.


W `agent/.env` ustaw `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, opcjonalnie
`LLM_BASE_URL`. Dostawcy: `openrouter`, `openai`, `ollama`, `custom`.
Ollama domyślnie używa `http://localhost:11434/v1`; podaj nazwę lokalnie
zainstalowanego modelu z obsługą narzędzi. `custom` wymaga adresu API zgodnego
z OpenAI Chat Completions. Dostępność i opłaty za modele zależą od dostawcy.
Dotychczasowe `OPENROUTER_MODEL` i `OPENROUTER_API_KEY` są nadal obsługiwane.

```sh
python esp32_agent.py --prompt "Pokaż programy"
python esp32_agent.py --resume
```

Agent to program w terminalu (`esp32-agent`). Odpowiedź pojawia się na bieżąco,
a przed każdą zmianą na płytce pyta o zgodę: `t` (raz), `z` (zawsze dla tej
operacji w tej sesji), Enter to odmowa. Przy `--prompt` bez terminala operacje
są odrzucane; `--yes` je zatwierdza.

Pamięć pinów: powiedz agentowi, co jest podłączone, albo użyj `/pin 25 lampa`,
`/pins`, `/unpin 25`. Inne komendy: `/programs`, `/doctor`, `/reset`, `/help`.
Rozmowa i opisy pinów są zapisywane w `.sessions/`.

Aplikacja desktopowa (macOS) korzysta z tego samego agenta: czat, potwierdzenia,
piny i stan płytki. `install.sh` tworzy `~/Applications/ESP32 Agent.app`;
w katalogu projektu uruchomisz ją przez `python agent/desktop.py`.
Pierwszą konfigurację (`esp32-agent --setup`) robi się na razie w terminalu.

W przeglądarce są tylko panel urządzeń (`/dashboard` trackera) i strona
instalacyjna. `app.py` to opcjonalny czat webowy, nie wchodzi do instalacji.

## Narzędzia harnessu

- `get_device_info` — wersja protokołu, piny i limity urządzenia.
- `save_program`, `get_program`, `list_programs` — trwałe definicje programów.
- `start_program`, `stop_program`, `delete_program` — zarządzanie wykonaniem.
- `get_program_status` — stan sekwencji, ostatnie odczyty wejść i błędy.
- `turn_led_on`, `turn_led_off`, `get_led_state`, `set_digital_output`,
  `read_digital_input`, `read_analog_input`, `set_pwm_output` — pojedyncze operacje.

Harness waliduje argumenty, wykonuje narzędzia i zwraca wyniki do modelu.
Firmware niezależnie waliduje definicje i obsługuje czas na urządzeniu.

## Format programu i wykonanie

Przykłady gotowych definicji są w `examples/`: `blink.json`, `input-pulse.json`,
`adc-pwm.json`. Tych samych plików używają testy C i Python.

```json
{
  "name": "blink",
  "autostart": true,
  "repeat": 0,
  "steps": [
    {"action": "digital_write", "pin": 2, "state": "high"},
    {"action": "wait", "milliseconds": 500},
    {"action": "digital_write", "pin": 2, "state": "low"},
    {"action": "wait", "milliseconds": 500}
  ]
}
```

Program ma `name` (1–32 znaków: litery ASCII, cyfry, `_`, `-`), opcjonalne
`autostart` (domyślnie false), `repeat` (domyślnie 1) oraz `steps` i/lub `rules`.

**Sekwencje:** kroki `digital_write`, `pwm_write`, `wait`. `repeat=0` powtarza
sekwencję bez końca i wymaga co najmniej jednego `wait`. Dodatnie `repeat`
określa liczbę przebiegów. Po ostatnim przebiegu `sequence_done=true`, ale
program pozostaje uruchomiony, utrzymuje ostatnie wyjścia i nadal wykonuje reguły.

**Reguły:** `input` = digital/analog, `pin`, `operator` = eq/gt/lt, `value`,
`output_pin`, `output` = digital/pwm, `on_value`, `off_value`, `mode`.

- `level`: spełniony warunek ustawia `on_value`, niespełniony `off_value`,
  także przy pierwszym odczycie.
- `rising`: przejście warunku z fałszu na prawdę uruchamia impuls o długości
  `duration_ms`. Po nim ustawiane jest `off_value`. Stan wysoki przy starcie
  nie wyzwala impulsu. Kolejne zbocze podczas impulsu przedłuża go.
- Cyfrowe wartości to 0/1; ADC to surowe 0–4095, nie temperatura ani napięcie;
  PWM to 0–255 przy 5 kHz. GPIO 34–39 wymagają zewnętrznego podciągania,
  jeśli wejście ma być podciągane.

**Zarządzanie:** `save_program` zapisuje w NVS i nie uruchamia programu.
`start_program` uruchamia go; ponowne wywołanie działającego programu go nie restartuje.
`stop_program` ustawia wszystkie jego wyjścia na LOW i zwalnia kanały PWM.
Przed zmianą lub usunięciem programu trzeba go zatrzymać.
`autostart=true` przywraca wykonanie po restarcie, od początku sekwencji.
Samo zatrzymanie nie wyłącza autostartu — zmień definicję, aby go wyłączyć.

Uruchomione programy rezerwują swoje wejścia i wyjścia. Nie mogą współdzielić
pinów między sobą ani z ręcznymi operacjami I/O. Reguły i sekwencja wewnątrz
programu mają odrębne wyjścia. Błąd sterownika zatrzymuje program i wyłącza
jego wyjścia; błąd jest widoczny w statusie. Wyłączanie jest ponawiane, jeśli
sterownik zwraca błąd.

### Limity pierwszej wersji

- 4 zapisane programy, do 32 kroków i 8 reguł każdy.
- Definicja do 3072 bajtów JSON, wiadomość MQTT do 4096 bajtów.
- `wait` i `duration_ms`: 20–3 600 000 ms; `repeat`: 0–1 000 000.
- Próbkowanie warunków co około 20 ms; nie jest to precyzyjny rejestrator szybkich zboczy.
- Wyjścia: `2,4,5,16,17,18,19,21,22,23,25,26,27,32,33`.
- Wejścia cyfrowe/ADC1: `32,33,34,35,36,39`.
- Do 8 kanałów PWM łącznie. Odrębny task publikuje odpowiedzi, więc
  wykonanie programów nie czeka na MQTT. Zapis NVS może chwilowo opóźnić obsługę.

## Protokół i konfiguracja urządzenia

Polecenia: `devices/<device_id>/commands`; odpowiedzi:
`devices/<device_id>/responses`. Korelacja przez `command_id`.
`ESP32_DEVICE_ID` w `include/secrets.h` i `MQTT_DEVICE_ID` w `agent/.env`
muszą być takie same (domyślnie `esp32-001`). Firmware weryfikuje CA brokera;
Python używa systemowego magazynu CA lub `MQTT_CA_FILE`.

Przykładowa wiadomość:

```json
{"command_id":"test-1","action":"start_program","name":"blink"}
```

Odpowiedź zawiera `success`, a przy błędzie `error`. `get_program` zwraca
definicję i status; `get_program_status` status z ostatnimi odczytami reguł.
Definicja programu w poleceniu `save_program` jest w polu `program`.

## Testy i paczka do udostępniania

```sh
pio run
python3 tests/run_firmware_tests.py
python -m unittest discover -s tests -p 'test_*.py' -v
python tools/package_release.py
```

Paczka: `dist/esp32-agent-harness.zip`, obok suma SHA-256. Zawiera źródła,
szablony konfiguracji, przykłady i testy, według jawnej listy plików.
Nie zawiera lokalnych haseł, kluczy, sesji rozmów ani skompilowanego firmware
z zaszytymi danymi Wi-Fi. Pliki `include/secrets.h` i `agent/.env` są lokalne.

Testy firmware kompilują rzeczywisty kod `main.c` jako C11, z symulowanym
sprzętem, zegarem i pamięcią. Sprawdzają sekwencje, warunki, impulsy,
konflikty pinów, zapis i odtwarzanie po restarcie oraz błędy sterowników.
Testy harnessu symulują odpowiedzi modelu i MQTT. Próba na fizycznym ESP32
wymaga wgrania firmware i skonfigurowanego brokera oraz modelu.
