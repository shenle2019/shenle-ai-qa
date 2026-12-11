"""修 ch07 里被转义坏掉的代码跨度（\\` -> `）。"""

from pathlib import Path

path = Path(__file__).resolve().parent.parent / "notes" / "ch07-testkit.md"
text = path.read_text(encoding="utf-8")
before = text.count("\\`")
fixed = text.replace("\\`", "`")
fixed = fixed.replace(".\\venv\\Scripts\\python.exe", ".\\venv\\Scripts\\python.exe")
path.write_text(fixed, encoding="utf-8")
print("fixed escapes:", before)
print("lines:", len(fixed.splitlines()))
