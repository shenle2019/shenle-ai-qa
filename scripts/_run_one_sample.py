"""把 samples.ts 的某一段写到临时 .py（UTF-8）再跑，避免 stdin 的 cp936 干扰。"""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "site" / ".vitepress" / "theme" / "samples.ts"


def extract(name: str) -> str:
    text = SAMPLES.read_text(encoding="utf-8")
    marker = f"export const {name} = `"
    start = text.index(marker) + len(marker)
    end = text.index("`", start)
    return text[start:end]


def run(name: str) -> int:
    code = extract(name)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{name}.py"
        path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={"PYTHONIOENCODING": "utf-8", "PATH": ""},
        )
    print(f"---- {name} rc = {proc.returncode} ----")
    print(proc.stdout[-2000:])
    if proc.returncode != 0:
        print(proc.stderr[-2500:])
    return proc.returncode


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else "platformQueue"))
