from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in sorted((ROOT / "notes" / "perf-lab").glob("*.md")):
    t = p.read_text(encoding="utf-8")
    for i, line in enumerate(t.splitlines(), 1):
        if 'raw.get("Type") == "Aggregated"' in line or 'raw.get("Name") == "Aggregated"' in line:
            print(p.name, i, line.strip()[:120])
