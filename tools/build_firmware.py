"""Build the universal firmware and collect the files the setup wizard flashes."""
import hashlib
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PARTS = {"bootloader.bin": "bootloader.bin", "partitions.bin": "partitions.bin",
         "firmware.bin": "app.bin"}


def main():
    local = ROOT / ".venv" / "bin" / "pio"
    pio = str(local) if local.exists() else shutil.which("pio")
    if not pio:
        raise SystemExit("Zainstaluj PlatformIO: pip install platformio")
    subprocess.run([pio, "run", "-e", "universal"], cwd=ROOT, check=True)
    target = ROOT / "firmware"
    target.mkdir(exist_ok=True)
    sums = []
    for source, name in PARTS.items():
        data = (ROOT / ".pio" / "build" / "universal" / source).read_bytes()
        (target / name).write_bytes(data)
        sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    (target / "SHA256SUMS").write_text("".join(sums))
    print(f"Gotowe: {target}")


if __name__ == "__main__":
    main()
