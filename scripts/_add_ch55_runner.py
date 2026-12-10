"""给 ch55 讲次文件补一个 `__main__` 运行器，并跑一遍验证。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "labs" / "ch55-collab-value" / "ch55_lessons_cases.py"

RUNNER = r'''

if __name__ == "__main__":
    for code, title, _body, fn_name in LESSONS:
        print(f"\n{'=' * 62}\n{code} {title}\n{'=' * 62}")
        globals()[fn_name]()
'''

text = MODULE.read_text(encoding="utf-8")
if 'if __name__ == "__main__"' not in text:
    MODULE.write_text(text.rstrip() + RUNNER, encoding="utf-8")
    print("runner appended")
else:
    print("runner already present")
