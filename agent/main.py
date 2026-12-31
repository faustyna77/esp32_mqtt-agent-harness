#!/usr/bin/env python3
"""
ESP32 Agent Harness – Terminal Interface (Claude Code Style)

Terminalowy interfejs uruchamiany z poziomu konsoli, wzorowany na
interfejsie Claude Code. Wykorzystuje ANSI escape codes do kolorów,
monospace formatting i terminalowego wyglądu.

Uruchamianie:
    python agent/main.py
    lub
    python3 -m agent.main
"""

import argparse
import json
import os
import sys
from pathlib import Path

# ANSI escape codes do kolorów terminalowych
class Colors:
    """Paleta kolorów przypominająca Claude Code terminal."""
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    
    # Tło i tło okna
    BG_BLACK = "\033[40m"
    BG_DARK = "\033[100m"
    BG_CHARCOAL = "\033[48;5;236m"
    
    # Tekst
    FG_WHITE = "\033[37m"
    FG_LIGHT_GRAY = "\033[38;5;250m"
    FG_MID_GRAY = "\033[38;5;245m"
    FG_SUBTLE = "\033[38;5;240m"
    
    # Akcentowe kolory (nawiązanie do Claude Code)
    ACCENT_GREEN = "\033[38;5;118m"  # zieleń terminalowa
    ACCENT_CYAN = "\033[38;5;51m"    # cyjan
    ACCENT_ORANGE = "\033[38;5;208m" # pomarańcz
    ACCENT_MAGENTA = "\033[38;5;129m" # fiolet
    ACCENT_YELLOW = "\033[38;5;226m"  # żółty
    
    # Ramki i separator
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"
    BRIGHT_RED = "\033[91m"

# Stałe interfejsu
WIDTH = 70
PROMPT_MARK = "→"


def format_user_input(text):
    """Formatuje tekst wprowadzany przez użytkownika."""
    return f"{Colors.BRIGHT_GREEN}{Colors.BOLD}Ty:{Colors.RESET} {Colors.FG_WHITE}{text}{Colors.RESET}"


def format_assistant_output(text, is_error=False):
    """Formatuje wyjście asystenta."""
    if is_error:
        color = Colors.BRIGHT_RED
    else:
        color = Colors.FG_LIGHT_GRAY
    return f"{Colors.BRIGHT_CYAN}Agent:{Colors.RESET} {color}{text}{Colors.RESET}"


def format_tool_call(tool_name):
    """Formatuje nazwę wywołanego narzędzia."""
    return f"{Colors.FG_SUBTLE}  → {Colors.BOLD}{tool_name}{Colors.RESET}"


def format_tool_error(error_msg):
    """Formatuje błąd narzędzia."""
    return f"{Colors.FG_SUBTLE}  ← {Colors.BRIGHT_RED}{error_msg}{Colors.RESET}"


def print_header():
    print(f"\n{Colors.BOLD}{Colors.ACCENT_CYAN}ESP32 Agent{Colors.RESET}"
          f"{Colors.FG_MID_GRAY}  steruj płytką zwykłym językiem · /help{Colors.RESET}\n")


def clean(text):
    """Model output must not move the cursor or repaint a confirmation prompt."""
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


HELP = """  /pins               pokaż, co jest podłączone do pinów
  /pin 25 przekaźnik  zapisz opis pinu
  /unpin 25           usuń opis pinu
  /programs           programy zapisane na płytce
  /doctor             sprawdź połączenie z płytką
  /reset              nowa rozmowa
  exit                zakończ (Ctrl+C przerywa odpowiedź)"""


class Terminal:
    """Prints the answer as it arrives and asks before anything changes on the board."""

    def __init__(self, ask=input, assume_yes=False):
        self.ask = ask
        self.assume_yes = assume_yes
        self.allowed = set()
        self.streaming = False
        self.printed = False

    def _end_line(self):
        if self.streaming:
            print()
            self.streaming = False

    def event(self, event):
        if event["type"] == "text":
            if not self.streaming:
                print(f"{Colors.BRIGHT_CYAN}Agent:{Colors.RESET} ", end="")
                self.streaming = True
            self.printed = True
            print(clean(event["text"]), end="", flush=True)
            return
        self._end_line()
        if event["type"] == "tool_call":
            print(format_tool_call(event["name"]), flush=True)
        elif event["result"].get("error"):
            print(format_tool_error(clean(str(event["result"]["error"]))), flush=True)

    def confirm(self, name, arguments):
        from pin_memory import load_pins
        self._end_line()
        pins = load_pins()
        notes = [f"GPIO {value} = {pins[value]}" for key, value in arguments.items()
                 if key.endswith("pin") and value in pins]
        print(f"{Colors.ACCENT_ORANGE}Operacja na płytce:{Colors.RESET} {name} "
              f"{clean(json.dumps(arguments, ensure_ascii=False))}")
        if notes:
            print(f"  {', '.join(notes)}")
        if self.assume_yes or name in self.allowed:
            return True
        answer = self.ask("  Wykonać? [t]ak / [N]ie / [z]awsze dla tej operacji: ").strip().lower()
        if answer in ("z", "zawsze"):
            self.allowed.add(name)
            return True
        return answer in ("t", "tak")

    def finish(self, answer):
        """Show the answer if it was not streamed, for example a provider error."""
        self._end_line()
        if not self.printed or answer.startswith(("Błąd modelu", "Przekroczono limit")):
            print(format_assistant_output(clean(answer), is_error=answer.startswith("Błąd")))
        self.printed = False


def slash_command(text):
    """Commands handled locally, without the model. Returns False for ordinary prompts."""
    from esp32_tools import get_device_info, list_programs
    from pin_memory import describe_pins, forget_pin, remember_pin

    command, _, rest = text.partition(" ")
    if command == "/help":
        print(HELP)
    elif command == "/pins":
        print(describe_pins() or "Brak opisów. Dodaj: /pin 25 przekaźnik lampy")
    elif command in ("/pin", "/unpin"):
        number, _, label = rest.strip().partition(" ")
        if not number.isdigit():
            print("Użycie: /pin 25 opis  albo  /unpin 25")
        else:
            result = (remember_pin(int(number), label) if command == "/pin"
                      else forget_pin(int(number)))
            print("Zapisano." if result["success"] else result["error"])
    elif command in ("/programs", "/doctor"):
        result = list_programs() if command == "/programs" else get_device_info()
        print(clean(json.dumps(result, ensure_ascii=False, indent=2)))
    elif command.startswith("/"):
        print("Nieznana komenda. /help")
    else:
        return False
    return True


def save_session(path, messages):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def main():
    """Główna pętla terminalowa agenta."""
    from agent import ESP32Agent
    from config import ENV_FILE, model_config
    from esp32_tools import get_device_info

    parser = argparse.ArgumentParser(description="ESP32 Agent — sterowanie płytką z terminala")
    parser.add_argument("--prompt", help="Wykonaj jedno polecenie zamiast uruchamiać czat")
    parser.add_argument("--yes", action="store_true",
                        help="Z --prompt: zatwierdź operacje na płytce bez pytania")
    parser.add_argument("--doctor", action="store_true", help="Sprawdź połączenie z ESP32")
    parser.add_argument("--setup", action="store_true",
                        help="Kreator: firmware, model AI i połączenie z płytką")
    parser.add_argument("--resume", action="store_true", help="Kontynuuj zapisaną rozmowę")
    parser.add_argument("--session", type=Path,
                        default=Path(__file__).resolve().parents[1] / ".sessions" / "terminal.json")
    args = parser.parse_args()
    print_header()

    first_run = (not ENV_FILE.exists() and sys.stdin.isatty()
                 and not (args.prompt or args.doctor or os.getenv("MQTT_HOST")))
    if args.setup or first_run:
        from setup_wizard import run_setup
        try:
            ready = run_setup()
        except (KeyboardInterrupt, EOFError):
            print("\nPrzerwano kreator.")
            return
        except Exception as exc:
            print(format_assistant_output(f"Kreator: {exc}", is_error=True))
            return
        if not ready or args.setup:
            return

    if args.doctor:
        print(json.dumps(get_device_info(), ensure_ascii=False, indent=2))
        return

    messages = None
    if args.resume and args.session.exists():
        messages = json.loads(args.session.read_text(encoding="utf-8"))

    terminal = Terminal(assume_yes=args.yes and bool(args.prompt))
    if args.prompt and not sys.stdin.isatty():
        terminal.ask = lambda _: ""  # nobody to ask: refuse

    def run(text):
        session = ESP32Agent(messages=messages, on_event=terminal.event, confirm=terminal.confirm)
        terminal.finish(session.chat(text))
        save_session(args.session, session.messages)
        return session.messages

    if args.prompt:
        run(args.prompt)
        return

    config = model_config()
    print(f"{Colors.FG_SUBTLE}Model: {config['provider']} | {config['model']}{Colors.RESET}\n")
    while True:
        try:
            text = input(f"{Colors.BOLD}Ty{Colors.RESET} {PROMPT_MARK} ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            break
        if not text:
            continue
        if text.lower() in {"exit", "quit"}:
            break
        try:
            if text == "/reset":
                messages = None
                save_session(args.session, ESP32Agent().messages)
                print("Rozmowa zresetowana.")
            elif not slash_command(text):
                messages = run(text)
                print()
        except KeyboardInterrupt:
            # The unfinished turn is dropped so that the history stays valid for the model.
            terminal._end_line()
            terminal.printed = False
            print("\nPrzerwano. Operacje wykonane przed przerwaniem zostają na płytce.")
        except Exception as exc:
            print(format_assistant_output(f"Błąd: {exc}", is_error=True))


if __name__ == "__main__":
    main()
