"""Validation and serialization for device provisioning inputs."""

from dataclasses import dataclass
import re


_DEVICE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@dataclass(frozen=True)
class ProvisioningConfig:
    device_id: str
    wifi_ssid: str
    wifi_password: str
    mqtt_host: str
    mqtt_port: int = 8883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_tls: bool = True

    def __post_init__(self):
        if not _DEVICE_ID.fullmatch(self.device_id):
            raise ValueError("device_id must contain only letters, digits, dot, underscore or dash")
        if not self.wifi_ssid or len(self.wifi_ssid.encode()) > 32:
            raise ValueError("wifi_ssid must contain 1 to 32 bytes")
        if len(self.wifi_password.encode()) > 64:
            raise ValueError("wifi_password must be at most 64 bytes")
        if not self.mqtt_host or len(self.mqtt_host) > 253:
            raise ValueError("mqtt_host is required and must be at most 253 characters")
        if not 1 <= self.mqtt_port <= 65535:
            raise ValueError("mqtt_port must be between 1 and 65535")

    def to_payload(self) -> dict:
        return {
            "device_id": self.device_id,
            "wifi_ssid": self.wifi_ssid,
            "wifi_password": self.wifi_password,
            "mqtt_host": self.mqtt_host,
            "mqtt_port": self.mqtt_port,
            "mqtt_username": self.mqtt_username,
            "mqtt_password": self.mqtt_password,
            "mqtt_tls": self.mqtt_tls,
        }
