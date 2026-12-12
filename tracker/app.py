"""HTTP API for the ESP32 tracker device registry."""

import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .database import DeviceRepository
from .heartbeat import listener_from_environment


class DeviceCreate(BaseModel):
    device_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class CommandCreate(BaseModel):
    command_id: str = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=100)
    parameters: dict = Field(default_factory=dict)


class Device(BaseModel):
    device_id: str
    name: str
    description: str
    status: str
    last_seen: str | None
    firmware_version: str | None
    protocol_version: int | None
    uptime_seconds: int | None
    wifi_rssi: int | None
    created_at: str


def default_database_path() -> Path:
    return Path(os.getenv("TRACKER_DB_PATH", "tracker.sqlite3"))


def create_app(database_path: str | Path | None = None) -> FastAPI:
    repository = DeviceRepository(database_path or default_database_path())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        listener = listener_from_environment(repository)
        _app.state.mqtt_listener = listener
        if listener:
            listener.start()
        try:
            yield
        finally:
            if listener:
                listener.stop()

    app = FastAPI(title="ESP32 Agent Tracker", version="0.1.0", lifespan=lifespan)
    app.state.repository = repository
    app.state.mqtt_listener = None

    @app.get("/dashboard", response_class=HTMLResponse)
    def dashboard() -> str:
        return """<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ESP32 Tracker</title><style>
body{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;background:#f6f7fb;color:#172033}
header{display:flex;justify-content:space-between;align-items:center}button{padding:.55rem .8rem;border:0;border-radius:.45rem;background:#2457d6;color:#fff;cursor:pointer}
table{width:100%;border-collapse:collapse;background:#fff;margin-top:1rem;box-shadow:0 2px 10px #0001}th,td{text-align:left;padding:.75rem;border-bottom:1px solid #e8eaf0}.status{font-weight:700}.online{color:#16803c}.offline{color:#b42318}
</style></head><body><header><h1>ESP32 Tracker</h1><button id="refresh">Odśwież</button></header>
<p id="message">Ładowanie urządzeń…</p><table><thead><tr><th>Urządzenie</th><th>Status</th><th>Ostatni heartbeat</th><th>RSSI</th><th>Firmware</th></tr></thead><tbody id="devices"></tbody></table>
<script>
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){const message=document.querySelector('#message');try{const response=await fetch('/api/devices');if(!response.ok)throw Error('HTTP '+response.status);const devices=await response.json();document.querySelector('#devices').innerHTML=devices.map(d=>`<tr><td><strong>${esc(d.name)}</strong><br><small>${esc(d.device_id)}</small></td><td class="status ${esc(d.status)}">${esc(d.status)}</td><td>${esc(d.last_seen||'—')}</td><td>${esc(d.wifi_rssi??'—')}</td><td>${esc(d.firmware_version||'—')}</td></tr>`).join('');message.textContent=`Urządzeń: ${devices.length}`;}catch(error){message.textContent='Błąd ładowania: '+error.message;}}document.querySelector('#refresh').addEventListener('click',load);load();
</script></body></html>"""

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/devices", response_model=list[Device])
    def list_devices() -> list[dict]:
        return repository.list()

    @app.post("/api/devices", response_model=Device, status_code=status.HTTP_201_CREATED)
    def create_device(payload: DeviceCreate) -> dict:
        try:
            return repository.create(payload.device_id, payload.name, payload.description)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Device ID already exists") from None

    @app.get("/api/devices/{device_id}", response_model=Device)
    def get_device(device_id: str) -> dict:
        repository.mark_stale()
        device = repository.get(device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        return device

    @app.post("/api/devices/{device_id}/commands", status_code=status.HTTP_201_CREATED)
    def create_command(device_id: str, payload: CommandCreate) -> dict:
        try:
            return repository.record_command(
                device_id, payload.command_id, payload.action, payload.parameters
            )
        except ValueError:
            raise HTTPException(status_code=404, detail="Device not found") from None
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Command ID already exists") from None

    @app.post("/api/devices/{device_id}/commands/{command_id}/response")
    def complete_command(device_id: str, command_id: str, payload: dict) -> dict:
        if repository.get(device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        rows = repository.list_commands(device_id, limit=500)
        if not any(row["command_id"] == command_id for row in rows):
            raise HTTPException(status_code=404, detail="Command not found")
        payload = dict(payload)
        payload["command_id"] = command_id
        return {"updated": repository.complete_command(command_id, payload)}

    @app.get("/api/devices/{device_id}/commands")
    def list_commands(device_id: str, limit: int = 100) -> list[dict]:
        if repository.get(device_id) is None:
            raise HTTPException(status_code=404, detail="Device not found")
        return repository.list_commands(device_id, limit)

    @app.delete("/api/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_device(device_id: str) -> Response:
        if not repository.delete(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return app


app = create_app()
