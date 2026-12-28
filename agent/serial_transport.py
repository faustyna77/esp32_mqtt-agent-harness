"""Line protocol with the ESP32 over its USB programming port."""
import json
import threading
import time

import serial
from serial.tools import list_ports

BAUDRATE = 115200
# CP210x, CH340, FTDI and native Espressif USB.
USB_VENDORS = {0x10C4, 0x1A86, 0x0403, 0x303A}


def find_ports():
    return sorted(port.device for port in list_ports.comports() if port.vid in USB_VENDORS)


def open_serial(port):
    connection = serial.Serial()
    connection.port = port
    connection.baudrate = BAUDRATE
    connection.timeout = 0.1
    # Keep the auto-reset lines released. Some adapters still reset the board on open,
    # which is why every first request waits for the firmware to answer.
    connection.dtr = False
    connection.rts = False
    connection.open()
    return connection


class SerialLink:
    """One persistent connection: reopening the port could restart the board."""

    def __init__(self, port, opener=open_serial):
        self.port = port
        self._connection = opener(port)
        self._buffer = b""
        self._ready = False
        self._lock = threading.Lock()

    def close(self):
        self._connection.close()

    def _exchange(self, line, timeout, accept):
        self._connection.reset_input_buffer()
        self._buffer = b""
        self._connection.write(("\n" + line + "\n").encode("utf-8"))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._buffer += self._connection.read(self._connection.in_waiting or 1)
            while b"\n" in self._buffer:
                raw, self._buffer = self._buffer.split(b"\n", 1)
                text = raw.decode("utf-8", "replace").strip()
                if not text.startswith("@res "):
                    continue  # ordinary firmware log
                try:
                    reply = json.loads(text[5:])
                except ValueError:
                    continue
                if isinstance(reply, dict) and accept(reply):
                    return reply
        return None

    def _info(self, timeout):
        deadline = time.monotonic() + timeout
        while True:
            reply = self._exchange("@info", 1, lambda r: r.get("type") == "info")
            if reply:
                self._ready = True
                return reply
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"ESP32 na {self.port} nie odpowiada. Wgraj firmware i zamknij monitor portu.")

    def info(self, timeout=15):
        with self._lock:
            return self._info(timeout)

    def command(self, payload, command_id, timeout=15):
        with self._lock:
            if not self._ready:
                self._info(timeout)
            reply = self._exchange(
                "@cmd " + payload, timeout,
                lambda r: r.get("command_id") == command_id or r.get("error") == "invalid command")
            if reply is None:
                self._ready = False
                raise TimeoutError("Brak potwierdzenia od ESP32 przez USB")
            return reply

    def configure(self, settings, timeout=10):
        with self._lock:
            if not self._ready:
                self._info(timeout)
            reply = self._exchange("@config " + json.dumps(settings), timeout,
                                   lambda r: r.get("type") == "config")
            self._ready = False  # the board restarts
            if not reply or not reply.get("success"):
                raise RuntimeError("ESP32 nie przyjęło konfiguracji")


_link = None


def shared_link(port=None):
    global _link
    if _link is None:
        if not port:
            ports = find_ports()
            if len(ports) != 1:
                raise ValueError("Ustaw ESP32_SERIAL_PORT w agent/.env (znalezione porty: "
                                 f"{', '.join(ports) or 'brak'})")
            port = ports[0]
        _link = SerialLink(port)
    return _link
