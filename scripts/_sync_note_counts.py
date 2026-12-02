"""把六篇笔记里的测试计数与实际 lab 对齐（本轮 lab 重写后数字变了）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "notes"

CH43_OLD = (
    "章节目录里还有一份早期独立实现（`labs/ch43-executor/executor.py`，用 `${var}` 与 `CaseError`，"
    "和 `platform_kit` 不是同一套 API），只用来对照思路，`pytest labs/ch43-executor -q` 实跑是 `8 passed in 0.09s`。"
)
CH43_NEW = (
    "章节目录里早期那份独立实现（用 `${var}` 与 `CaseError`，和 `platform_kit` 不是同一套 API）"
    "已在本轮重写中删除，能力全部并入 `labs/_shared/platform_kit/executor.py`；"
    "本章自己的测试是 `pytest labs/ch43-executor -q` → `12 passed in 0.09s`"
    "（12 条：断言七种算子、软断言、重试、变量三源、脱敏、限步数）。"
)

INSERTS = [
    (
        "ch41-config",
        "对应的 pytest 断言在 `test_e2e.py:77-101`：",
        "本章自己的测试是 `pytest labs/ch41-config -q` → `14 passed in 0.4s`"
        "（继承、覆盖、默认值、嵌套、脱敏、缺 base_url、懒展开、版本不匹配等）。\n\n"
        "对应的 pytest 断言在 `test_e2e.py:77-101`：",
    ),
    (
        "ch42-assets",
        "对应的 pytest 在 `test_e2e.py:104-122`：",
        "本章自己的测试是 `pytest labs/ch42-assets -q` → `12 passed in 0.3s`"
        "（解析、六条规则各自的触发与豁免、门槛、入库版本、diff）。\n\n"
        "对应的 pytest 在 `test_e2e.py:104-122`：",
    ),
]


def main() -> None:
    path = ROOT / "ch43-executor.md"
    text = path.read_text(encoding="utf-8")
    if CH43_OLD in text:
        path.write_text(text.replace(CH43_OLD, CH43_NEW, 1), encoding="utf-8")
        print("ch43: rewritten")
    elif "12 passed in 0.09s" in text:
        print("ch43: already patched")
    else:
        print("ch43: MISS")

    for name, anchor, payload in INSERTS:
        p = ROOT / f"{name}.md"
        t = p.read_text(encoding="utf-8")
        if payload.splitlines()[0] in t:
            print(f"{name}: already patched")
            continue
        if anchor not in t:
            print(f"{name}: MISS anchor")
            continue
        p.write_text(t.replace(anchor, payload, 1), encoding="utf-8")
        print(f"{name}: inserted")


if __name__ == "__main__":
    main()
