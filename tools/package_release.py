"""Build a source ZIP with an explicit manifest for redistribution."""
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    "README.md", "LICENSE", ".gitignore", "requirements.txt", "platformio.ini",
    "CMakeLists.txt", "sdkconfig.defaults", "dependencies.lock", "app.py",
    "configure.py", "esp32_agent.py", "include/secrets.example.h", "agent/.env.example",
]
PATTERNS = ["src/*.c", "src/*.h", "src/CMakeLists.txt", "src/idf_component.yml", "agent/*.py",
            "agent/requirements.txt", "examples/*.json", "tests/*.py", "tests/*.c", "tools/*.py"]


def build_release(destination=None):
    destination = destination or ROOT / "dist" / "esp32-agent-harness.zip"
    paths = {ROOT / name for name in FILES}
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
    print(build_release())
