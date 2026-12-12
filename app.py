#!/usr/bin/env python3
"""
ESP32 Agent Harness – Claude Code Terminal Style

Terminalowy interfejs inspirowany Claude Code w wersji desktopowej.
Wygląda jak konsola deweloperska z monospace fontem, ciemnym tłem i
zielonym akcentem (nawiązanie do klasycznego terminala).

Użycie:
    source .venv/bin/activate
    python app.py

Następnie otwórz http://127.0.0.1:7860
"""

import os
import sys
from pathlib import Path

import gradio as gr

sys.path.insert(0, str(Path(__file__).parent / "agent"))

from agent import ESP32Agent
from config import model_config


# ── Kolory terminalu Claude Code ────────────────────────────────────
# Inspiration: klassic dark terminal with green accent
TERMINAL_BG = "#0a0a0f"       # bardzo ciemne tło
TERMINAL_FG = "#d4d4c8"       # jasny tekst (blady szary)
TERMINAL_CURSOR = "#a8a8a8"   # kolor kursora
ACCENT_GREEN = "#b5bd68"      # zieleń terminalowa (Claude Code accent)
ACCENT_ORANGE = "#c8a365"     # pomarańcz dla ważnych wiadomości
WHITE = "#ffffff"
CYAN = "#8abeb7"
MAGENTA = "#b16286"
YELLOW = "#d19a66"


# ── Niestandardowe CSS w stylu terminalu Claude Code ────────────────
_custom_css = """
/* Główne tło aplikacji – kolor "terminalowego czerni" */
.gr-block {
    background: #0a0a0f !important;
    font-family: "Fira Code", "JetBrains Mono", "Consolas", monospace !important;
    color: #d4d4c8 !important;
}

/* Chatbot – wygląd terminala */
.gr-chatbot {
    background: #0a0a0f !important;
    border: none !important;
    padding: 0 !important;
    margin: 0 !important;
}

/* Wiadomości – przypominające wiersze terminala */
.gr-chatbot [data-message-author="user"] {
    background: #0a0a0f !important;
    border-left: 3px solid #b5bd68 !important;
    border-radius: 0 4px 4px 4px !important;
    padding: 8px 12px !important;
    margin: 4px 0 !important;
    line-height: 1.4 !important;
}

/* Wiadomości asystenta */
.gr-chatbot [data-message-author="assistant"] {
    background: #0a0a0f !important;
    border-left: 3px solid #c8a365 !important;
    border-radius: 0 4px 4px 4px !important;
    padding: 8px 12px !important;
    margin: 4px 0 !important;
    line-height: 1.4 !important;
}

/* Blok kodu wewnątrz wiadomości – styl monospace */
.gr-chatbot code {
    background: #1a1a24 !important;
    color: #d4d4c8 !important;
    border-radius: 2px !important;
    padding: 2px 6px !important;
    font-family: "Fira Code", "JetBrains Mono", "Consolas", monospace !important;
    font-size: 85% !important;
    border: 1px solid #3a3a4a !important;
    margin: 2px 0 !important;
}

/* Pole tekstowe – gdzie wpisujemy komendy */
.gr-textbox {
    background: #12121a !important;
    color: #d4d4c8 !important;
    border: 1px solid #3a3a4a !important;
    border-radius: 0 !important;
    padding: 8px 12px !important;
    font-family: "Fira Code", "JetBrains Mono", "Consolas", monospace !important;
    font-size: 90% !important;
    margin: 4px 0 !important;
}

/* Przycisk wyślij – mały, dyskretny */
.gr-button-primary {
    background: #b5bd68 !important;
    border: none !important;
    border-radius: 0 !important;
    color: #0a0a0f !important;
    font-weight: bold !important;
    padding: 4px 12px !important;
    font-family: "Fira Code", "JetBrains Mono", monospace !important;
}

/* Przycisk hover */
.gr-button-primary:hover {
    background: #d19a66 !important;
    color: #0a0a0f !important;
}

/* Przykłady – jak polecenia do wykonania */
.gr-example {
    background: #1a1a24 !important;
    border: 1px solid #3a3a4a !important;
    border-radius: 4px !important;
    padding: 8px 12px !important;
    margin: 4px 0 !important;
    color: #8abeb7 !important;
    font-family: "Fira Code", "JetBrains Mono", monospace !important;
    font-size: 85% !important;
}

/* Nagłówek tytułu – subtelny */
.gr-header {
    background: transparent !important;
}

/* Kontener wiadomości – brak zbędnego paddingu */
.gr-chatbot .markdown {
    padding: 4px 8px !important;
}

/* Focus outline – subtelny neon-zielony */
.gr-textbox:focus {
    outline: 1px solid #b5bd68 !important;
    outline-offset: -1px !important;
}

/* Redukcja spacingu – gęstszy terminal */
.gr-chatbot > .markdown p {
    margin-bottom: 6px !important;
}

/* Scrollbar – dyskretny */
.gr-chatbot ::-webkit-scrollbar {
    width: 6px !important;
}
.gr-chatbot ::-webkit-scrollbar-thumb {
    background: #3a3a4a !important;
    border-radius: 3px !important;
}
"""

# ── Nagłówek aplikacji ─────────────────────────────────────────────
HEADER_TEXT = r"""
╔═════════════════════════════════════════════════════════════════╗
║                                                                 ║
║   ██████╗ ██████╗  ██████╗ ██████╗ ██████╗  ██████╗ ███████╗        ║
║  ██╔═════╝ ██╔══██╗██╔═══██╗██╔══██╗██╔══██╗██╔═══██╗██╔════╝        ║
║  ██║  ███╗██████╔╝██║   ██║██████╔╝██████╔╝██║   ██║█████╗          ║
║  ██║   ██║██╔══██╗██║   ██║██╔══██╗██╔══██╗██║   ██║██╔══╝          ║
║  ╚██████╔╝██║  ██║╚██████╔╝██║  ██║██║  ██║╚██████╔╝███████╗        ║
║   ╚═════╝ ╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝ ╚═════╝ ╚══════╝        ║
║                                                                 ║
║   ESP32 Agent Harness – Terminal Interface                      ║
║   Natural language I/O for ESP32 GPIO, ADC, PWM and rules.      ║
║                                                                 ║
╚══════════════════════════════════════════════════════════════════╝
"""


def respond(message, history, messages):
    """Odpowiada na wiadomość użytkownika, uruchamiając agenta ESP32."""
    try:
        model_config()
        agent = ESP32Agent(messages=messages if history else None)
        answer = agent.chat(message)
        return answer, agent.messages
    except Exception as exc:
        # Terminalowy format błędu
        error_msg = f"{CYAN}[ERROR]{WHITE} {exc}"
        return error_msg, messages


# ── Budowanie interfejsu terminalowego ───────────────────────────────
with gr.Blocks(title="ESP32 Agent – Terminal") as demo:
    # Nagłówek na górze – wygląd terminala
    gr.HTML(value=HEADER_TEXT, elem_id="terminal-header")

    conversation = gr.State(value=None)

    gr.ChatInterface(
        respond,
        additional_inputs=[conversation],
        additional_outputs=[conversation],
        title="ESP32 Agent Harness",
        description="Natural language control for ESP32 GPIO, ADC, PWM and rules.",
        examples=[
            ["Migaj LED na GPIO 2 co pół sekundy, również po restarcie."],
            ["Gdy GPIO 34 przejdzie z 0 na 1, włącz GPIO 25 na 5 sekund."],
            ["Pokaż zapisane programy i ich stan."],
        ],
        # Dostosowanie komponentu chatbox – brak czcionki domyślnej Gradio
        textbox=gr.Textbox(
            placeholder="Wpisz polecenie (np. 'Migaj LED na GPIO 2')...",
            container=False,
            scale=4,
        ),
    )

if __name__ == "__main__":
    demo.launch(
        server_name=os.getenv("HOST", "127.0.0.1"),
        server_port=int(os.getenv("PORT", "7860")),
        css=_custom_css,
    )