# Instrukcja: od sterowania LED do sterowania GPIO przez AI

Ta instrukcja jest dla projektu, w którym działa już:

- ESP32 połączone z Wi-Fi i brokerem MQTT;
- agent Python z komendami `włącz LED`, `wyłącz LED`, `jaki jest stan LED`;
- czat Gradio wdrożony na Render.

Celem jest dodanie komendy języka naturalnego, na przykład:

```text
ustaw GPIO 25 na wysoki przez 10 sekund
```

Agent ma zamienić ją na wywołanie narzędzia, Python ma wysłać MQTT, a ESP32 ma ustawić wybrany pin i po określonym czasie przywrócić bezpieczny stan `LOW`.

## Ważna zasada

Nowa funkcja nie powstaje tylko w jednym pliku. Trzeba zachować ten sam kontrakt na całej ścieżce:

```text
tekst użytkownika
→ LLM i tool registry
→ funkcja Python
→ MQTT JSON
→ firmware ESP32
→ MQTT response
→ odpowiedź agenta
```

Broker MQTT pozostaje bez zmian. Nadal używamy tych samych topiców `commands` i `responses`.

## Krok 1: zaplanuj wiadomość MQTT

Najpierw ustal format nowej komendy. Dla wyjścia cyfrowego użyj akcji `digital_write`.

```json
{
  "command_id": "unikalny-identyfikator",
  "action": "digital_write",
  "pin": 25,
  "state": "high",
  "duration_seconds": 10
}
```

Znaczenie pól:

- `action` — rodzaj akcji: `digital_write`;
- `pin` — numer GPIO;
- `state` — `high` albo `low`;
- `duration_seconds` — opcjonalny czas działania w sekundach.

Odpowiedź ESP32 powinna mieć podobny kształt:

```json
{
  "command_id": "unikalny-identyfikator",
  "action": "digital_write",
  "success": true,
  "pin": 25,
  "state": "high",
  "duration_seconds": 10
}
```

Checkpoint: zanim zaczniesz kodować, wiesz dokładnie jakie dane są wysyłane i zwracane.

## Krok 2: ogranicz listę bezpiecznych GPIO

Nie pozwalaj modelowi sterować dowolnym pinem ESP32. W `src/main.cpp` utwórz listę pinów, których student rzeczywiście używa jako wyjścia.

Przykład:

```cpp
constexpr int OUTPUT_PINS[] = {
    2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33
};
```

Każda komenda musi zostać sprawdzona przez firmware. Jeśli `pin` nie znajduje się na liście, ESP32 zwraca błąd i nie wykonuje polecenia.

Nie używaj GPIO `6–11`: są zajęte przez pamięć flash ESP32. GPIO `34–39` są tylko wejściami, więc nie mogą sterować LED, przekaźnikiem ani silnikiem.

Checkpoint: firmware może odrzucić niebezpieczny albo nieobsługiwany pin.

## Krok 3: dodaj akcję w firmware ESP32

Plik do zmiany:

```text
src/main.cpp
```

W funkcji obsługującej wiadomość MQTT istnieją warunki dla `led_on` i `led_off`. Dodaj kolejny warunek dla `digital_write`.

Firmware musi:

1. odczytać `pin`, `state` i opcjonalne `duration_seconds` z JSON;
2. sprawdzić, czy pin jest na liście `OUTPUT_PINS`;
3. sprawdzić, czy `state` ma wartość `high` albo `low`;
4. ustawić `pinMode(pin, OUTPUT)`;
5. ustawić `digitalWrite(pin, HIGH)` lub `digitalWrite(pin, LOW)`;
6. opublikować odpowiedź MQTT z `success`, `pin` i `state`.

Przykładowa logika ustawienia stanu:

```cpp
pinMode(pin, OUTPUT);
digitalWrite(pin, state == "high" ? HIGH : LOW);
```

Checkpoint: ESP32 rozpoznaje `digital_write`, waliduje dane i zawsze odsyła odpowiedź MQTT.

## Krok 4: dodaj czas działania bez blokowania ESP32

Nie używaj:

```cpp
delay(10000);
```

Taki kod zablokuje obsługę MQTT na 10 sekund.

Zamiast tego zapisz:

- numer GPIO;
- czas zakończenia obliczony przez `millis()`;
- stan, który ma zostać ustawiony po zakończeniu.

W `loop()` regularnie sprawdzaj, czy czas minął. Po czasie dla wyjścia cyfrowego ustaw:

```cpp
digitalWrite(pin, LOW);
```

Ogranicz czas, na przykład do `1–3600` sekund. Jeśli użytkownik poda większą liczbę albo liczbę ujemną, firmware powinien zwrócić błąd.

Checkpoint: LED lub przekaźnik może działać przez określony czas, a MQTT nadal odpowiada w tym czasie.

## Krok 5: rozszerz klienta MQTT w Pythonie

Plik do zmiany:

```text
agent/mqtt_client.py
```

Na początku klient wysyła tylko nazwę akcji, na przykład `led_on`. Zmień go tak, aby mógł dołączyć dodatkowe parametry do JSON:

```text
pin
state
duration_seconds
```

Funkcja `send_command(...)` powinna nadal:

1. wygenerować `command_id`;
2. zasubskrybować topic odpowiedzi;
3. opublikować JSON na topic poleceń;
4. czekać tylko na odpowiedź z tym samym `command_id`;
5. zwrócić wynik albo błąd timeoutu.

Checkpoint: Python może wysłać pełny JSON z parametrami, a nie tylko tekst `led_on`.

## Krok 6: dodaj funkcję narzędzia dla agenta

Plik do zmiany:

```text
agent/esp32_tools.py
```

Dodaj funkcję o jasnej nazwie, na przykład:

```text
set_digital_output(pin, state, duration_seconds=None)
```

Ta funkcja nie steruje GPIO bezpośrednio. Jej jedynym zadaniem jest wywołanie MQTT:

```text
send_command("digital_write", pin=pin, state=state, duration_seconds=duration_seconds)
```

Checkpoint: istnieje jedna funkcja Python, która mapuje parametry narzędzia LLM na kontrakt MQTT z kroku 1.

## Krok 7: zarejestruj narzędzie dla LLM

Plik do zmiany:

```text
agent/tool_registry.py
```

Dodaj funkcję do `TOOL_FUNCTIONS`, a następnie opisz jej parametry:

- `pin` — tylko numery z listy bezpiecznych wyjść;
- `state` — tylko `high` lub `low`;
- `duration_seconds` — opcjonalne, od 1 do 3600.

Przykładowe znaczenie dla modelu:

```text
set_digital_output(pin=25, state="high", duration_seconds=10)
```

Lista pinów musi być ograniczona także po stronie Python. Jednak firmware z kroku 3 nadal jest ostateczną ochroną.

Checkpoint: model widzi narzędzie i jego parametry, więc potrafi zamienić polskie polecenie na prawidłowe wywołanie.

## Krok 8: zaktualizuj system prompt

Plik do zmiany:

```text
agent/agent.py
```

Dopisz, że agent:

- potrafi ustawić GPIO na `high` lub `low`;
- przekazuje czas w sekundach, gdy użytkownik go poda;
- nie używa pinów spoza parametrów narzędzia;
- nie twierdzi, że operacja się udała, jeśli ESP32 zwróciło błąd;
- po czasie przywraca wyjście do `LOW`.

Przykłady intencji użytkownika:

```text
ustaw GPIO 25 na wysoki
ustaw GPIO 25 na wysoki przez 10 sekund
ustaw GPIO 26 na niski
```

Checkpoint: agent wie, kiedy użyć nowego narzędzia i jakie ma ograniczenia.

## Krok 9: opcjonalnie dodaj przykład w Gradio

Plik do zmiany:

```text
app.py
```

Gradio nie potrzebuje nowej logiki — przekazuje tekst do istniejącego agenta. Możesz tylko zmienić opis i dodać przykładową komendę:

```text
ustaw GPIO 25 na wysoki przez 10 sekund
```

Checkpoint: student widzi w webowym czacie przykład nowej możliwości.

## Krok 10: dodaj test Python

Utwórz test, który nie łączy się z prawdziwym brokerem. Test ma sprawdzić, czy funkcja:

```text
set_digital_output(25, "high", 10)
```

wywołuje MQTT z:

```text
action = "digital_write"
pin = 25
state = "high"
duration_seconds = 10
```

Dodaj też test dla braku czasu, aby sprawdzić, że opcjonalny parametr nie jest wysyłany jako przypadkowa wartość.

Checkpoint: zmiana w Pythonie jest sprawdzalna bez fizycznego ESP32.

## Krok 11: zbuduj i wgraj firmware

Kolejność pracy:

```text
1. uruchom testy Python
2. zbuduj firmware PlatformIO
3. wgraj firmware przez USB na ESP32
4. otwórz serial monitor
5. sprawdź połączenie Wi-Fi i MQTT
6. wyślij komendę z terminala lub Gradio
```

Przed testem z prawdziwym GPIO upewnij się, że masz LED z rezystorem, bezpieczny moduł przekaźnika albo inne testowe urządzenie. Nie podłączaj silników i serw bez odpowiedniego, zewnętrznego zasilania.

Checkpoint: serial monitor pokazuje połączenie z MQTT, a agent otrzymuje odpowiedź z tym samym `command_id`.

## Krok 12: commit, push i Render

Gdy test lokalny działa:

```text
commit
→ push do GitHub
→ Render wykonuje automatyczny deploy Pythona i Gradio
```

Pamiętaj: Render wdraża tylko część Python/web. Nie wgrywa firmware na ESP32. Po każdej zmianie `src/main.cpp` student musi osobno podłączyć płytkę USB i wykonać upload firmware.

## Kolejne funkcje

Po `digital_write` można dodać:

- `digital_read(pin)` — odczyt przycisku;
- `analog_read(pin)` — odczyt ADC, np. potencjometru;
- `pwm_write(pin, duty, duration_seconds)` — jasność LED lub sterownik silnika.

Serwomechanizm wymaga osobnego narzędzia. Nie używaj zwykłego PWM dla LED, ponieważ serwo potrzebuje sygnału 50 Hz i osobnego zasilania 5 V.

# Dokładne zmiany plik po pliku

Poniższa część nie opisuje już tylko koncepcji. Mówi dokładnie, co student ma zmienić w każdym pliku projektu LED.

## Mapa zmian

| Plik | Co zrobić |
| --- | --- |
| `src/main.cpp` | dodać walidację GPIO, akcję `digital_write`, timer oraz odpowiedź MQTT |
| `agent/mqtt_client.py` | pozwolić `send_command` dołączać parametry do JSON |
| `agent/esp32_tools.py` | dopisać funkcję `set_digital_output` |
| `agent/tool_registry.py` | opisać parametry narzędzia dla LLM |
| `agent/agent.py` | dopisać reguły użycia GPIO do `SYSTEM_PROMPT` |
| `app.py` | opcjonalnie zmienić przykłady w czacie |
| `tests/` | dodać test payloadu i funkcji narzędzia |

Nie zmieniaj topiców MQTT, danych brokera, `.env` ani `include/secrets.h`.

## Dokładna zmiana 1: `agent/mqtt_client.py`

Znajdź obecną funkcję:

```python
def send_command(action, timeout=15):
```

Bezpośrednio nad nią wklej:

```python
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
```

Zmień nagłówek funkcji na:

```python
def send_command(action, timeout=15, **parameters):
```

W funkcji znajdź tworzenie `payload = json.dumps({...})` i zastąp je dokładnie tym:

```python
payload = json.dumps(
    build_command_payload(command_id, action, **parameters)
)
```

Po tej zmianie Python umie wysłać nie tylko `action`, ale też `pin`, `state` i `duration_seconds`.

## Dokładna zmiana 2: `agent/esp32_tools.py`

Na początku pliku, pod importem `send_command`, wklej listy pinów:

```python
OUTPUT_PINS = [2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33]
INPUT_PINS = [32, 33, 34, 35, 36, 39]
ANALOG_INPUT_PINS = [32, 33, 34, 35, 36, 39]
```

Na końcu tego pliku dopisz:

```python
def set_digital_output(pin, state, duration_seconds=None):
    return send_command(
        "digital_write",
        pin=pin,
        state=state,
        duration_seconds=duration_seconds,
    )
```

To jest most pomiędzy LLM a MQTT. Nie dodawaj tutaj `digitalWrite` — ta funkcja działa wyłącznie na ESP32 w C++.

## Dokładna zmiana 3: `agent/tool_registry.py`

W imporcie z `esp32_tools` dopisz:

```python
OUTPUT_PINS,
set_digital_output,
```

W słowniku `TOOL_FUNCTIONS` dopisz:

```python
"set_digital_output": set_digital_output,
```

Do listy `TOOLS` dopisz ten cały obiekt:

```python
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
}
```

W funkcji `execute_tool` usuń warunek, który odrzuca wszystkie argumenty:

```python
if arguments:
    return {"error": "To narzędzie nie przyjmuje argumentów"}
```

Ostatnia linia tej funkcji powinna wyglądać tak:

```python
return TOOL_FUNCTIONS[name](**arguments)
```

## Dokładna zmiana 4: `agent/agent.py`

W zmiennej `SYSTEM_PROMPT`, pod istniejącą listą narzędzi LED, dopisz:

```text
- set_digital_output(pin, state, duration_seconds?) — stan wysoki albo niski

Gdy użytkownik podaje GPIO, użyj numeru pinu w wywołaniu narzędzia.
Gdy prosi o ustawienie na określony czas, przekaż duration_seconds w sekundach.
GPIO z czasem wraca po zakończeniu do LOW.
Nie używaj pinów spoza listy dostępnej w parametrach narzędzia.
```

## Dokładna zmiana 5: `src/main.cpp`

Firmware jest najważniejszą częścią. W nim trzeba dodać walidację, wykonanie komendy, timer oraz odpowiedź MQTT. Nie pomijaj żadnego z tych elementów.

### 5a. Pod `LED_PIN` dodaj konfigurację

```cpp
constexpr int OUTPUT_PINS[] = {
    2, 4, 5, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33
};
constexpr int MAX_DURATION_SECONDS = 3600;
```

### 5b. Przed `onMessage(...)` dodaj sprawdzanie pinu

```cpp
bool isAllowedOutputPin(int pin) {
    for (int allowedPin : OUTPUT_PINS) {
        if (allowedPin == pin) {
            return true;
        }
    }
    return false;
}
```

### 5c. W `onMessage(...)` dodaj gałąź dla nowej akcji

Pod istniejącą linią:

```cpp
bool success = true;
```

dodaj zmienne, które zostaną wpisane do odpowiedzi MQTT dopiero po zakończeniu wszystkich warunków:

```cpp
String errorMessage = "";
int responsePin = -1;
String responseState = "";
int responseDuration = 0;
```

Następnie wstaw tę gałąź po istniejących warunkach `led_on` i `led_off`:

```cpp
else if (action == "digital_write") {
    int pin = command["pin"] | -1;
    String state = command["state"] | "";
    int durationSeconds = command["duration_seconds"] | 0;

    if (!isAllowedOutputPin(pin)) {
        success = false;
        errorMessage = "Niedozwolony pin wyjsciowy";
    } else if (state != "high" && state != "low") {
        success = false;
        errorMessage = "Stan musi byc high albo low";
    } else if (durationSeconds < 0 || durationSeconds > MAX_DURATION_SECONDS) {
        success = false;
        errorMessage = "Czas musi byc od 0 do 3600 sekund";
    } else {
        pinMode(pin, OUTPUT);
        digitalWrite(pin, state == "high" ? HIGH : LOW);
        responsePin = pin;
        responseState = state;
        responseDuration = durationSeconds;
    }
}
```

Ten fragment wykonuje trwałe HIGH/LOW. Aby czas działał poprawnie, trzeba jeszcze dodać mechanizm z kroku 5d.

Później w istniejącej części, w której tworzysz `JsonDocument response`, pod liniami z `command_id` i `success`, dopisz:

```cpp
if (responsePin >= 0) {
    response["pin"] = responsePin;
}
if (responseState != "") {
    response["state"] = responseState;
}
if (responseDuration > 0) {
    response["duration_seconds"] = responseDuration;
}
if (!success) {
    response["error"] = errorMessage;
}
```

### 5d. Nie używaj `delay()` dla czasu

Nie wklejaj `delay(durationSeconds * 1000)`. Zablokowałoby to MQTT.

Dodaj strukturę przechowującą aktywny timer, np. nad `onMessage(...)`:

```cpp
struct TimedOutput {
    bool active = false;
    int pin = -1;
    uint32_t stopAt = 0;
};

TimedOutput timedOutput;
```

Po poprawnym `digitalWrite(...)`, gdy `durationSeconds > 0`, dopisz:

```cpp
timedOutput.active = true;
timedOutput.pin = pin;
timedOutput.stopAt = millis() + durationSeconds * 1000UL;
```

Na początku funkcji `loop()` dodaj:

```cpp
if (
    timedOutput.active &&
    static_cast<int32_t>(millis() - timedOutput.stopAt) >= 0
) {
    digitalWrite(timedOutput.pin, LOW);
    timedOutput.active = false;
}
```

To jest minimalna wersja dla jednego czasowego wyjścia naraz. Jeżeli student chce obsługiwać równocześnie wiele pinów, tworzy tablicę `TimedOutput` zamiast jednej zmiennej.

### 5e. Zachowaj odpowiedź MQTT

Po obsłużeniu nowej akcji nadal musi wykonać się istniejący kod:

```cpp
serializeJson(response, output);
mqtt.publish(RESPONSE_TOPIC, output.c_str());
```

Bez tej odpowiedzi Python po 15 sekundach zgłosi błąd:

```text
Brak potwierdzenia od ESP32 przez MQTT
```

## Dokładna zmiana 6: `app.py`

Nie zmieniaj funkcji `respond(...)`. Gradio nie musi znać MQTT ani pinów. Zmień tylko przykłady w `gr.ChatInterface`:

```python
examples=[
    "ustaw GPIO 25 na wysoki przez 10 sekund",
    "ustaw GPIO 26 na niski",
]
```

## Dokładna zmiana 7: test przed wgraniem na ESP32

Utwórz plik:

```text
tests/test_esp32_tools.py
```

Test powinien sprawdzić, że wywołanie:

```python
set_digital_output(25, "high", 10)
```

wywołuje dokładnie:

```python
send_command(
    "digital_write",
    pin=25,
    state="high",
    duration_seconds=10,
)
```

## Dokładna zmiana 8: build, upload i test

Po zmianach student wykonuje kolejno:

```text
1. test Python
2. pio run
3. pio run --target upload
4. pio device monitor --baud 115200
5. test w terminalu albo w Gradio
```

Testowa komenda:

```text
ustaw GPIO 25 na wysoki przez 10 sekund
```

ESP32 musi odpowiedzieć na topicu `responses`. Dopiero potem student robi commit i push. Render wdroży zmiany Python/Gradio automatycznie, ale firmware zawsze trzeba wgrać ręcznie przez USB.

## Gotowa, pełna wersja referencyjna

Kompletne działające pliki są w repozytorium referencyjnym w commicie `245e79f`:

```text
https://github.com/faustyna77/esp32_mqtt-agent-harness/tree/245e79f
```

Najważniejszy plik firmware do porównania:

```text
https://github.com/faustyna77/esp32_mqtt-agent-harness/blob/245e79f/src/main.cpp
```

Jeżeli student ma problem z ręcznym scaleniem, agent powinien przeczytać jego obecne pliki, porównać je z tym kontraktem i wprowadzić tylko potrzebne zmiany.
