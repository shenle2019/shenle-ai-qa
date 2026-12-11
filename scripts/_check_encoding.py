"""编码体检：查 notes / site / labs 里的 UTF-8 BOM 与非常规换行。

用法：python scripts/_check_encoding.py [--fix]
有 BOM 的文件在 --fix 时会就地剥掉 BOM（不动内容）。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = ("notes", "site", "labs")
SUFFIXES = {".md", ".py", ".yaml", ".yml", ".json", ".ts", ".vue", ".css"}


def iter_files():
    for folder in TARGETS:
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in SUFFIXES and "node_modules" not in path.parts:
                if ".vitepress/dist" in str(path) or ".vitepress/cache" in str(path):
                    continue
                yield path


def main() -> int:
    fix = "--fix" in sys.argv
    bom, crlf, fixed = [], [], 0
    for path in iter_files():
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            bom.append(path.relative_to(ROOT).as_posix())
            if fix:
                path.write_bytes(raw[3:])
                fixed += 1
        body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
        if b"\r\n" in body:
            crlf.append(path.relative_to(ROOT).as_posix())

    print(f"BOM 文件 {len(bom)} 个" + (f"，已剥 {fixed} 个" if fix else ""))
    for item in bom[:20]:
        print("  -", item)
    print(f"CRLF 文件 {len(crlf)} 个")
    for item in crlf[:20]:
        print("  -", item)
    return 0 if not bom else 1


if __name__ == "__main__":
    raise SystemExit(main())
