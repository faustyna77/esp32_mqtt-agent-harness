import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

import pin_memory
from desktop import DesktopApi


def chunk(text=None, name=None):
    calls = [NS(index=0, id="1", function=NS(name=name, arguments="{}"))] if name else None
    return NS(choices=[NS(delta=NS(content=text, tool_calls=calls))])


class DesktopTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "threads"
        patcher = patch.object(pin_memory, "MEMORY_DIR", Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait_for(self, api, kind):
        seen = []
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            seen += api.poll()
            for event in seen:
                if event["type"] == kind:
                    return event
            time.sleep(0.01)
        self.fail(f"brak zdarzenia {kind}: {seen}")

    def run_turn(self, choice):
        script = [[chunk(name="turn_led_on")], [chunk("Gotowe.")]]
        with patch("agent.chat_completion", side_effect=script), \
                patch("agent.execute_tool", return_value={"success": True}) as execute:
            api = DesktopApi(self.folder)
            self.assertTrue(api.send("Włącz diodę"))
            request = self.wait_for(api, "confirm")
            self.assertFalse(api.send("drugie"))
            execute.assert_not_called()
            if choice is None:
                api.stop()
                self.wait_for(api, "stopped")
            else:
                api.answer(request["id"], choice)
                self.wait_for(api, "done")
        return execute

    def test_hardware_waits_for_the_button(self):
        self.run_turn("yes").assert_called_once_with("turn_led_on", {})
        self.assertEqual(len(list(self.folder.glob("*.json"))), 1)

    def test_refusal_and_stop_do_not_touch_hardware(self):
        self.run_turn("no").assert_not_called()
        saved = DesktopApi(self.folder).threads()
        self.run_turn(None).assert_not_called()
        self.assertEqual(len(DesktopApi(self.folder).threads()), len(saved))

    def test_conversations_can_be_switched_and_deleted(self):
        self.run_turn("no")
        api = DesktopApi(self.folder)
        first = api.threads()[0]
        self.assertEqual(first["title"], "Włącz diodę")
        self.assertTrue(api.reset())
        self.assertEqual(api.history(), [])
        self.assertTrue(api.open(first["id"]))
        self.assertEqual(api.history()[0]["text"], "Włącz diodę")
        with self.assertRaises(ValueError):
            api.delete("../../agent/.env")
        self.assertTrue(api.delete(first["id"]))
        self.assertEqual(api.threads(), [])


if __name__ == "__main__":
    unittest.main()
