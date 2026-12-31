"""Desktop window for the same agent the terminal uses."""
import json
import re
import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import ESP32Agent
from config import model_config
from esp32_tools import get_device_info, list_programs
from pin_memory import forget_pin, load_pins, remember_pin

ROOT = Path(__file__).resolve().parents[1]
PAGE = Path(__file__).with_name("ui") / "index.html"


class Cancelled(BaseException):
    """Not an Exception, so the agent does not turn a stop request into an answer."""


class DesktopApi:
    """Methods the page calls. The page polls for events, so no script is injected into it."""

    def __init__(self, folder=ROOT / ".sessions" / "desktop"):
        self._folder = Path(folder)
        self._events = []
        self._lock = threading.Lock()
        self._worker = None
        self._stop = threading.Event()
        self._answered = threading.Event()
        self._pending = None
        self._choice = "no"
        self._allowed = set()
        self._thread = uuid.uuid4().hex
        self._messages = None
        newest = self.threads()
        if newest:
            self._load(newest[0]["id"])

    def _path(self, identifier):
        # The page supplies the identifier, so it must never become an arbitrary path.
        if not re.fullmatch(r"[0-9a-f]{32}", str(identifier)):
            raise ValueError("Niepoprawny identyfikator rozmowy")
        return self._folder / f"{identifier}.json"

    def _read(self, path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _load(self, identifier):
        messages = self._read(self._path(identifier))
        if messages is not None:
            self._thread, self._messages = identifier, messages

    def threads(self):
        """Saved conversations, newest first, titled by their first request."""
        found = []
        for path in sorted(self._folder.glob("*.json"), key=lambda p: p.stat().st_mtime_ns,
                           reverse=True):
            title = next((m["content"] for m in self._read(path) or []
                          if m.get("role") == "user" and m.get("content")), None)
            if title and re.fullmatch(r"[0-9a-f]{32}", path.stem):
                found.append({"id": path.stem, "title": title[:60],
                              "active": path.stem == self._thread})
        return found

    def history(self):
        return [{"role": m["role"], "text": m["content"]} for m in self._messages or []
                if m.get("role") in ("user", "assistant") and m.get("content")]

    def open(self, identifier):
        if self._busy():
            return False
        self._allowed.clear()
        self._load(identifier)
        return self._thread == identifier

    def delete(self, identifier):
        if self._busy():
            return False
        self._path(identifier).unlink(missing_ok=True)
        if identifier == self._thread:
            self.reset()
        return True

    def _emit(self, **event):
        with self._lock:
            self._events.append(event)

    def poll(self):
        with self._lock:
            events, self._events = self._events, []
        return events

    def state(self):
        try:
            config = model_config()
            model = f"{config['provider']} · {config['model']}"
        except ValueError as exc:
            model = f"Brak konfiguracji: {exc}. Uruchom w terminalu: esp32-agent --setup"
        return {"model": model, "history": self.history(), "pins": self._pins()}

    def _pins(self):
        return [{"pin": pin, "label": label} for pin, label in sorted(load_pins().items())]

    def save_pin(self, pin, label):
        if not str(pin).isdigit():
            return {"error": "Podaj numer GPIO", "pins": self._pins()}
        result = remember_pin(int(pin), str(label))
        return {"error": result.get("error"), "pins": self._pins()}

    def remove_pin(self, pin):
        forget_pin(int(pin))
        return {"pins": self._pins()}

    def device(self):
        try:
            return {"info": get_device_info(), "programs": list_programs()}
        except Exception as exc:
            return {"error": str(exc)}

    def _busy(self):
        return bool(self._worker and self._worker.is_alive())

    def send(self, text):
        text = str(text).strip()
        if not text or self._busy():
            return False
        self._stop.clear()
        self._worker = threading.Thread(target=self._run, args=(text,), daemon=True)
        self._worker.start()
        return True

    def stop(self):
        if self._busy():
            self._stop.set()
            self._choice = "no"
            self._answered.set()

    def reset(self):
        """Start a new conversation; the previous one stays in the list."""
        if self._busy():
            return False
        self._thread, self._messages = uuid.uuid4().hex, None
        self._allowed.clear()
        return True

    def answer(self, identifier, choice):
        if self._pending == identifier:
            self._pending = None
            self._choice = choice
            self._answered.set()

    def _check_stop(self):
        if self._stop.is_set():
            raise Cancelled

    def _on_event(self, event):
        self._check_stop()
        if event["type"] == "text":
            self._emit(type="text", text=event["text"])
        elif event["type"] == "tool_call":
            self._emit(type="tool", name=event["name"])
        elif event["result"].get("error"):
            self._emit(type="tool_error", text=str(event["result"]["error"]))

    def _confirm(self, name, arguments):
        self._check_stop()
        if name in self._allowed:
            return True
        pins = load_pins()
        notes = [f"GPIO {value} = {pins[value]}" for key, value in arguments.items()
                 if key.endswith("pin") and value in pins]
        self._answered.clear()
        self._choice = "no"
        self._pending = identifier = f"{threading.get_ident()}-{id(arguments)}"
        self._emit(type="confirm", id=identifier, name=name,
                   arguments=json.dumps(arguments, ensure_ascii=False), notes=", ".join(notes))
        self._answered.wait()
        self._check_stop()
        if self._choice == "always":
            self._allowed.add(name)
        return self._choice in ("yes", "always")

    def _run(self, text):
        try:
            session = ESP32Agent(messages=self._messages, on_event=self._on_event,
                                 confirm=self._confirm)
            answer = session.chat(text)
            self._check_stop()
            self._messages = session.messages
            self._folder.mkdir(parents=True, exist_ok=True)
            self._path(self._thread).write_text(
                json.dumps(self._messages, ensure_ascii=False), encoding="utf-8")
            self._emit(type="done", answer=answer)
        except Cancelled:
            # As with Ctrl+C in the terminal, the unfinished turn leaves the history.
            self._emit(type="stopped")
        except Exception as exc:
            self._emit(type="error", text=str(exc))


def main():
    try:
        import webview
    except ImportError:
        raise SystemExit("Zainstaluj okno aplikacji: pip install pywebview")
    api = DesktopApi()
    window = webview.create_window("ESP32 Agent", url=str(PAGE), js_api=api,
                                   width=1040, height=720, min_size=(760, 520))
    window.events.closed += api.stop
    webview.start()


if __name__ == "__main__":
    main()
