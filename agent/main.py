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


def print_header():
    """Wyświetla nagłówek terminalu w stylu Claude Code."""
    header = f"""
{Colors.BG_DARK}{Colors.FG_WHITE}
{Colors.BOLD}╔{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═╗{Colors.RESET}{Colors.RESET}
{Colors.BOLD}║{Colors.RESET} {Colors.ACCENT_CYAN}ESP32 Agent Harness — Terminal Interface{Colors.RESET} {Colors.BOLD}║{Colors.RESET}
{Colors.BOLD}║{Colors.RESET} {Colors.FG_SUBTLE}Natural language I/O for ESP32 GPIO, ADC, PWM and rules.{Colors.RESET} {Colors.BOLD}║{Colors.RESET}
{Colors.BOLD}║{Colors.RESET} {Colors.FG_MID_GRAY}Wpisz polecenie lub '/' aby zobaczyć dostępne opcje.{Colors.RESET} {Colors.BOLD}║{Colors.RESET}
{Colors.BOLD}╚{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═{Colors.DIM}═{Colors.BOLD}═╝{Colors.RESET}

{Colors.FG_SUBTLE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{Colors.RESET}
"""
    print(header)


def print_divider():
    """Wyświetracz podziału w terminalu."""
    print(f"{Colors.FG_SUBTLE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{Colors.RESET}")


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


def get_available_commands():
    """Zwraca słownik dostępnych skrótów."""
    return {
        "/help": "Pokaż pomoc",
        "/reset": "Nowa rozmowa",
        "exit": "Zakończ działanie",
        "/doctor": "Sprawdź konfigurację",
    }


def print_help():
    """Wyświetla pomoc dostępnych poleceń."""
    print_divider()
    print(f"{Colors.BOLD}DOSTĘPNE POLECENIA:{Colors.RESET}")
    print_divider()
    commands = get_available_commands()
    max_key_len = max(len(k) for k in commands.keys())
    for key, desc in commands.items():
        print(f"  {Colors.BOLD}{key:<10}{Colors.RESET} {Colors.FG_SUBTLE}{desc}{Colors.RESET}")
    print_divider()


def main():
    """Główna pętla terminalowa agenta."""
    from agent import ESP32Agent
    from config import ENV_FILE, model_config
    from esp32_tools import get_device_info

    ROOT = Path(__file__).resolve().parents[1]

    def save_session(path, messages):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    def tool_event(event):
        if event["type"] == "tool_call":
            print(format_tool_call(event["name"]), flush=True)
        elif event["result"].get("error"):
            print(format_tool_error(event["result"]["error"]), flush=True)

    print_header()

    doctor_mode = False
    messages = None

    # Parsing argumentów
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="ESP32 Agent Harness — programowanie przez terminal",
    )
    parser.add_argument("--prompt", help="Wykonaj jedno polecenie zamiast uruchamiać czat")
    parser.add_argument(
        "--doctor", action="store_true", help="Sprawdź konfigurację i połączenie z ESP32"
    )
    parser.add_argument(
        "--setup", action="store_true", help="Kreator: firmware, model AI i połączenie z płytką"
    )
    parser.add_argument("--resume", action="store_true", help="Kontynuuj zapisaną rozmowę")
    parser.add_argument(
        "--session",
        type=Path,
        default=ROOT / ".sessions" / "terminal.json",
    )
    args = parser.parse_args()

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

    if args.prompt:
        a = ESP32Agent(on_event=tool_event)
        result = a.chat(args.prompt)
        print(format_assistant_output(result))
        save_session(args.session, a.messages)
        return

    # Tryb czatu
    config = model_config()
    if args.resume and args.session.exists():
        messages = json.loads(args.session.read_text(encoding="utf-8"))

    print(f"{Colors.FG_SUBTLE}Inicjalizacja modelu: {config['provider']} | {config['model']}{Colors.RESET}")
    print()

    # Główna pętla
    while True:
        try:
            # Prompt w stylu terminalu
            text = input(
                f"{Colors.BOLD}{Colors.FG_MID_GRAY}Ty{Colors.RESET} {Colors.FG_SUBTLE}{PROMPT_MARK}{Colors.RESET} "
            ).strip()

            if not text:
                continue

            # Obsługa poleceń specjalnych
            if text.lower() in {"exit", "quit"}:
                print(f"{Colors.FG_SUBTLE}Żegnam! Do zobaczenia przy kolejnej {Colors.BOLD}sesji{Colors.FG_SUBTLE}.{Colors.RESET}")
                break

            if text == "/reset":
                messages = None
                save_session(args.session, ESP32Agent(on_event=tool_event).messages)
                print("Rozmowa zresetowana.")
                continue

            if text == "/help":
                print_help()
                continue

            if text == "/doctor":
                print_divider()
                print(json.dumps(get_device_info(), ensure_ascii=False, indent=2))
                print_divider()
                continue

            # Zwykłe polecenie do agenta
            if text:
                # Pokaż, że agent "myśli" (wyświetlaj wywołania narzędzi)
                session = ESP32Agent(messages=messages, on_event=tool_event)
                result = session.chat(text)
                messages = session.messages
                print()
                print(format_assistant_output(result))
                print()
                save_session(args.session, messages)

        except (KeyboardInterrupt, EOFError):
            print(f"\n{Colors.FG_SUBTLE}Zakończono działanie agenta.{Colors.RESET}")
            break
        except Exception as exc:
            print(format_assistant_output(f"Błąd: {exc}", is_error=True))
            print()


if __name__ == "__main__":
    main()