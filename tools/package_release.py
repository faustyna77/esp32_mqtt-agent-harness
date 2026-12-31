"""Build the release ZIP (sources and firmware) and pin its checksum in install.sh."""
import hashlib
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "README.md", "LICENSE", ".gitignore", "requirements.txt", "platformio.ini",
    "CMakeLists.txt", "mcp_server.py", "sdkconfig.defaults", "dependencies.lock",
    "configure.py", "esp32_agent.py", "include/secrets.example.h", "agent/.env.example",
]
PATTERNS = ["src/*.c", "src/*.h", "src/CMakeLists.txt", "src/idf_component.yml", "agent/*.py", "agent/ui/*.html",
            "agent/requirements.txt", "examples/*.json", "tests/*.py", "tests/*.c", "tools/*.py"]


FIRMWARE = ["firmware/bootloader.bin", "firmware/partitions.bin", "firmware/app.bin"]


def pin_checksum(digest, installer=ROOT / "install.sh"):
    text, count = re.subn(r'(?m)^RELEASE_SHA256=".*"$', f'RELEASE_SHA256="{digest}"',
                          installer.read_text())
    if count != 1:
        raise ValueError("install.sh: brak linii RELEASE_SHA256")
    installer.write_text(text)


def build_release(destination=None):
    destination = destination or ROOT / "dist" / "esp32-agent-harness.zip"
    paths = {ROOT / name for name in FILES + FIRMWARE}
    for pattern in PATTERNS:
        paths.update(ROOT.glob(pattern))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            if not path.is_file() or path.is_symlink():
                raise ValueError(f"Brak pliku wydania: {path.relative_to(ROOT)}")
            archive.write(path, Path("esp32-agent-harness") / path.relative_to(ROOT))
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(".zip.sha256").write_text(f"{digest}  {destination.name}\n")
    return destination


if __name__ == "__main__":
    archive = build_release()
    pin_checksum(hashlib.sha256(archive.read_bytes()).hexdigest())
    print(archive)
