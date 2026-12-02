"""playground 说明段对齐真实情况：运行时约 12 MB、全页 14 段样例。"""

from pathlib import Path

PLAY = Path(__file__).resolve().parent.parent / "site" / "labs" / "playground.md"

OLD = "首次运行会下载一次运行时（约 10 MB），之后走缓存，几乎瞬开。整页共用同一份运行时，所以第二段起是秒开的。"
NEW = (
    "首次运行会下载一次运行时（约 12 MB），之后走缓存，几乎瞬开；整页共用同一份运行时，所以第二段起是秒开的。"
    "全页 14 段样例：前六段是语言基础，第 7–8 段是 AI 应用（上下文窗口、token 延迟），"
    "第 9–14 段是平台零件（配置展开、资产校验、执行器断言、计划队列、报告门槛、GRR 与 Task Spec 也各占两段）。"
)


def main() -> None:
    text = PLAY.read_text(encoding="utf-8")
    if NEW.split("；")[0] in text:
        print("already patched")
        return
    if OLD not in text:
        print("MISS anchor")
        return
    PLAY.write_text(text.replace(OLD, NEW, 1), encoding="utf-8")
    print("playground intro updated")


if __name__ == "__main__":
    main()
