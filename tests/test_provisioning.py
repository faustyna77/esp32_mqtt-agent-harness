import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "agent"))
from provisioning import ProvisioningConfig


class ProvisioningConfigTests(unittest.TestCase):
    def test_builds_device_payload(self):
        config = ProvisioningConfig("board-1", "Office", "wifi-pass", "mqtt.example")
        self.assertEqual(config.to_payload()["mqtt_port"], 8883)
        self.assertTrue(config.to_payload()["mqtt_tls"])

    def test_rejects_invalid_device_and_port(self):
        with self.assertRaises(ValueError):
            ProvisioningConfig("bad id", "Office", "", "mqtt.example")
        with self.assertRaises(ValueError):
            ProvisioningConfig("board-1", "Office", "", "mqtt.example", 70000)


if __name__ == "__main__":
    unittest.main()
