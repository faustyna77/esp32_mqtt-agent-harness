"""Optional audit client for the tracker HTTP API."""

import json
import os
import urllib.error
import urllib.request
from urllib.parse import quote


class TrackerClient:
    def __init__(self, base_url: str, device_id: str, timeout: float = 2.0):
        self.base_url = base_url.rstrip("/")
        self.device_id = device_id
        self.timeout = timeout

    @classmethod
    def from_environment(cls, device_id: str):
        base_url = os.getenv("TRACKER_URL", "").strip()
        return cls(base_url, device_id) if base_url else None

    def _post(self, path: str, payload: dict) -> None:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout):
                pass
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, TimeoutError):
            # MQTT control must keep working when the optional tracker is down.
            pass

    def record_command(
        self, command_id: str, action: str, parameters: dict
    ) -> None:
        self._post(
            f"/api/devices/{quote(self.device_id, safe='')}/commands",
            {"command_id": command_id, "action": action, "parameters": parameters},
        )

    def complete_command(self, command_id: str, response: dict) -> None:
        self._post(
            f"/api/devices/{quote(self.device_id, safe='')}/commands/{quote(command_id, safe='')}/response",
            response,
        )
