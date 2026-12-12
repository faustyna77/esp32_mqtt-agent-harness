"""Compile the real firmware command handler with a simulated hardware backend."""
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CJSON = ROOT / "managed_components" / "espressif__cjson" / "cJSON"


def main():
    if not (CJSON / "cJSON.c").exists():
        raise SystemExit("Run `pio run` first to download the cJSON component.")
    with tempfile.TemporaryDirectory(prefix="firmware-tests-") as temporary:
        output = Path(temporary)
        subprocess.run([
            os.getenv("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic-errors",
            "-I", str(CJSON),
            str(ROOT / "tests" / "test_commands.c"), str(CJSON / "cJSON.c"),
            "-lm", "-o", str(output / "commands-test"),
        ], check=True)
        subprocess.run([str(output / "commands-test")], check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
