import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agent"))

import mcp_server
import pin_memory
from tool_registry import CONFIRM_TOOLS, TOOL_FUNCTIONS


class McpTest(unittest.TestCase):
    def tools(self):
        return {tool.name: tool for tool in asyncio.run(mcp_server.mcp.list_tools())}

    def test_offers_everything_the_agent_can_do_and_marks_changes(self):
        tools = self.tools()
        self.assertLessEqual(set(TOOL_FUNCTIONS), set(tools))
        for name in CONFIRM_TOOLS:
            self.assertTrue(tools[name].annotations.destructiveHint, name)

    @patch("esp32_tools.send_command", return_value={"success": True})
    def test_program_is_validated_before_it_is_sent(self, send):
        program = json.loads((ROOT / "examples/blink.json").read_text())
        asyncio.run(mcp_server.mcp.call_tool("save_program", {"program": program}))
        send.assert_called_once_with("save_program", program=program)
        program["steps"][0]["pin"] = 6
        with self.assertRaises(Exception):
            asyncio.run(mcp_server.mcp.call_tool("save_program", {"program": program}))
        send.assert_called_once()

    def test_pin_notes_are_shared_with_the_agent(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(pin_memory, "MEMORY_DIR", Path(folder)):
            asyncio.run(mcp_server.mcp.call_tool("remember_pin", {"pin": 25, "label": "lampa"}))
            self.assertEqual(pin_memory.load_pins(), {25: "lampa"})


if __name__ == "__main__":
    unittest.main()
