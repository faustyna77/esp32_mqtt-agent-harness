import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

import pin_memory
from agent import ESP32Agent
from main import Terminal, slash_command
from tool_registry import CONFIRM_TOOLS, TOOL_FUNCTIONS, TOOL_SCHEMAS, needs_confirmation


def silently(function, *arguments):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = function(*arguments)
    return result, output.getvalue()


class TerminalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(pin_memory, "MEMORY_DIR", Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pins_are_remembered_and_sent_to_the_model_only(self):
        silently(slash_command, "/pin 25 przekaźnik\x1b[2J lampy")
        self.assertEqual(pin_memory.load_pins(), {25: "przekaźnik [2J lampy"})
        agent = ESP32Agent()
        sent = agent._request_messages()
        self.assertNotIn("lampy", sent[0]["content"])
        self.assertEqual(sent[1]["role"], "user")
        self.assertIn('"25": "przekaźnik', sent[1]["content"])
        self.assertEqual(len(agent.messages), 1)
        silently(slash_command, "/unpin 25")
        self.assertEqual(pin_memory.load_pins(), {})

    def test_reads_that_drive_pins_and_memory_writes_need_approval(self):
        self.assertLessEqual({"i2c_read", "read_bme280_temperature", "remember_pin",
                              "forget_pin"}, CONFIRM_TOOLS)

    def test_reading_a_pin_that_may_be_driven_needs_approval(self):
        for name in ("read_digital_input", "read_analog_input"):
            self.assertTrue(needs_confirmation(name, {"pin": 32}))
            self.assertTrue(needs_confirmation(name, {"pin": 33}))
            self.assertFalse(needs_confirmation(name, {"pin": 34}))

    def test_confirmation_shows_the_pin_and_defaults_to_no(self):
        pin_memory.remember_pin(25, "lampa")
        answers = iter(["", "t", "z"])
        terminal = Terminal(ask=lambda _: next(answers))
        arguments = {"pin": 25, "state": True}
        allowed, shown = silently(terminal.confirm, "set_digital_output", arguments)
        self.assertFalse(allowed)
        self.assertIn("GPIO 25 = lampa", shown)
        results = [silently(terminal.confirm, "set_digital_output", arguments)[0]
                   for _ in range(3)]
        self.assertEqual(results, [True, True, True])

    def test_answer_is_printed_as_it_arrives_without_control_codes(self):
        terminal = Terminal()
        _, shown = silently(terminal.event, {"type": "text", "text": "Go\x1b[2Jtowe"})
        self.assertIn("Go[2Jtowe", shown)
        self.assertNotIn("\x1b[2J", shown)
        _, rest = silently(terminal.finish, "Gotowe")
        self.assertNotIn("Gotowe", rest)

    def test_every_tool_has_a_schema_and_approvals_name_real_tools(self):
        self.assertEqual(set(TOOL_FUNCTIONS), set(TOOL_SCHEMAS))
        self.assertLessEqual(CONFIRM_TOOLS, set(TOOL_FUNCTIONS))


if __name__ == "__main__":
    unittest.main()
