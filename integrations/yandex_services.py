"""Run the bundled Yandex connection checks from the project root."""
from pathlib import Path
import runpy

SCRIPT = Path(__file__).resolve().parents[1] / "skills/yandex-services/scripts/check.py"

if __name__ == "__main__":
    runpy.run_path(str(SCRIPT), run_name="__main__")
