import copy
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

from agent import ESP32Agent
from config import model_config
from esp32_tools import save_program
from program_schema import validate_program
from tool_registry import execute_tool


def chunk(text=None, calls=None):
    return NS(choices=[NS(delta=NS(content=text, tool_calls=calls))])


def call(arguments, name=None, identifier=None):
    return NS(index=0, id=identifier, function=NS(name=name, arguments=arguments))


class ProgramTests(unittest.TestCase):
    def test_real_examples_validate(self):
        for path in (ROOT / "examples").glob("*.json"):
            with self.subTest(path=path):
                validate_program(json.loads(path.read_text()))

    @patch("esp32_tools.send_command")
    def test_invalid_program_is_never_sent(self, send):
        program = json.loads((ROOT / "examples/blink.json").read_text())
        program["steps"][0]["pin"] = 6
        with self.assertRaises(ValueError):
            save_program(program)
        send.assert_not_called()

    def test_cross_field_validation(self):
        base = json.loads((ROOT / "examples/input-pulse.json").read_text())
        for change in [{"output_pin": 34}, {"on_value": 128}, {"value": 5}, {"mode": "level"}]:
            candidate = copy.deepcopy(base)
            candidate["rules"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_program(candidate)

    def test_tool_arguments_are_validated(self):
        self.assertFalse(execute_tool("start_program", {"name": "../bad"})["success"])
        self.assertFalse(execute_tool("start_program", ["bad"])["success"])
        self.assertIn("error", execute_tool("nonexistent", {}))


class HarnessTests(unittest.TestCase):
    @patch("agent.execute_tool")
    @patch("agent.chat_completion")
    def test_streamed_tool_call_returns_result_to_model(self, completion, execute):
        completion.side_effect = [
            [chunk(calls=[call('{"na', "start_program", "call-1")]),
             chunk(calls=[call('me":"blink"}')])],
            [chunk("Program działa.")],
        ]
        execute.return_value = {"success": True, "status": {"running": True}}
        events = []
        agent = ESP32Agent(on_event=events.append, confirm=lambda name, arguments: True)
        self.assertEqual(agent.chat("Uruchom blink"), "Program działa.")
        execute.assert_called_once_with("start_program", {"name": "blink"})
        self.assertEqual(agent.messages[-2]["role"], "tool")
        self.assertEqual(agent.messages[-2]["tool_call_id"], "call-1")
        self.assertTrue(json.loads(agent.messages[-2]["content"])["success"])
        self.assertEqual([e["type"] for e in events], ["tool_call", "tool_result", "text"])

    @patch("agent.execute_tool")
    @patch("agent.chat_completion")
    def test_hardware_change_needs_approval(self, completion, execute):
        for confirm in (None, lambda name, arguments: False):
            completion.side_effect = [
                [chunk(calls=[call("{}", "turn_led_on", "1")])], [chunk("Nie włączam.")]]
            agent = ESP32Agent(confirm=confirm)
            agent.chat("Włącz diodę")
            self.assertFalse(json.loads(agent.messages[-2]["content"])["success"])
        execute.assert_not_called()

    @patch("agent.chat_completion")
    def test_bad_tool_json_is_recoverable(self, completion):
        completion.side_effect = [[chunk(calls=[call("{broken", "start_program", "bad")])], [chunk("Poprawię argumenty.")]]
        agent = ESP32Agent()
        agent.chat("Start")
        self.assertFalse(json.loads(agent.messages[-2]["content"])["success"])

    @patch("agent.chat_completion", side_effect=RuntimeError("offline"))
    def test_provider_error_keeps_valid_history(self, completion):
        agent = ESP32Agent()
        self.assertIn("offline", agent.chat("Start"))
        self.assertEqual(agent.messages[-1]["role"], "assistant")

    def test_browser_sessions_do_not_share_history(self):
        first = ESP32Agent()
        second = ESP32Agent(messages=first.messages)
        second.messages.append({"role": "user", "content": "test"})
        self.assertEqual(len(first.messages), 1)


class ConfigurationTests(unittest.TestCase):
    @patch("config.load_configuration")
    def test_provider_switching_and_legacy_configuration(self, load):
        configurations = [
            ({"LLM_PROVIDER": "ollama", "LLM_MODEL": "local-model"}, "http://localhost:11434/v1"),
            ({"OPENROUTER_MODEL": "test/model", "OPENROUTER_API_KEY": "test-key"}, "https://openrouter.ai/api/v1"),
            ({"LLM_PROVIDER": "custom", "LLM_MODEL": "test", "LLM_BASE_URL": "http://localhost:1234/v1"}, "http://localhost:1234/v1"),
        ]
        for env, url in configurations:
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertEqual(model_config()["base_url"], url)

    @patch("config.load_configuration")
    def test_missing_key_has_clear_error(self, load):
        with patch.dict(os.environ, {"LLM_PROVIDER": "openai", "LLM_MODEL": "test"}, clear=True):
            with self.assertRaisesRegex(ValueError, "LLM_API_KEY"):
                model_config()
