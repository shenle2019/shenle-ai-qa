"""把 MySQL 45 讲的 PDF 抽成纯文本（产物落 docs/_mysql_src/）。

用系统 python（已装 pypdf）运行：
    "C:\\Users\\Administrator\\AppData\\Local\\Programs\\Python\\Python38\\python.exe" scripts\\_extract_mysql_pdfs.py

逐文件结果与异常都写进 docs/_mysql_src/_manifest.txt，不依赖 stdout。
"""

import traceback
from pathlib import Path

from pypdf import PdfReader

SRC = Path(r"D:\huaceedu\006-100020801-专栏课-林晓斌-MySQL 实战 45 讲（完结）")
OUT = Path(__file__).resolve().parent.parent / "docs" / "_mysql_src"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    ok = 0
    for pdf in sorted(SRC.glob("*/*.pdf")):
        name = pdf.stem
        if "_20190823_" in name:
            lines.append(f"SKIP {name}")
            continue
        try:
            reader = PdfReader(str(pdf))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
            (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
            lines.append(f"OK {name} pages={len(reader.pages)} chars={len(text)}")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            lines.append(f"FAIL {name} {type(exc).__name__}: {exc}")
            lines.append(traceback.format_exc())
    lines.append(f"TOTAL ok={ok}")
    (OUT / "_manifest.txt").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
