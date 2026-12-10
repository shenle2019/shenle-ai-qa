"""补齐 playground.md 的 import 与说明文字（第 15–18 段）。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "labs" / "playground.md"

NEW_IMPORTS = ["aiPromptInterface", "aiLatencyBudget", "aiRegressionDiff", "aiRagRetrieval"]

OLD_INTRO = (
    "首次运行会下载一次运行时（约 12 MB），之后走缓存，几乎瞬开；整页共用同一份运行时，"
    "所以第二段起是秒开的。全页 14 段样例：前六段是语言基础，第 7–8 段是 AI 应用"
    "（上下文窗口、token 延迟），第 9–14 段是平台零件（配置展开、资产校验、执行器断言、"
    "计划队列、报告门槛、GRR 与 Task Spec 也各占两段）。"
)
NEW_INTRO = (
    "首次运行会下载一次运行时（约 12 MB），之后走缓存，几乎瞬开；整页共用同一份运行时，"
    "所以第二段起是秒开的。全页 18 段样例：前六段是语言基础，第 7–8 段是 AI 应用"
    "（上下文窗口、token 延迟），第 9–14 段是平台零件（配置展开、资产校验、执行器断言、"
    "计划队列、报告门槛、GRR 与 Task Spec 也各占两段），第 15–18 段是 AI 专项"
    "（Prompt 接口化、性能预算、回归对比、RAG 检索）。"
)


def main() -> None:
    text = PAGE.read_text(encoding="utf-8")
    missing = [name for name in NEW_IMPORTS if f"  {name}," not in text]
    if missing:
        text = text.replace(
            "  platformGate,\n} from",
            "".join(f"  {name},\n" for name in missing) + "  platformGate,\n} from",
            1,
        )
    if OLD_INTRO in text:
        text = text.replace(OLD_INTRO, NEW_INTRO, 1)
    elif "全页 18 段样例" not in text:
        raise SystemExit("说明段落没匹配上，手工检查")
    PAGE.write_text(text, encoding="utf-8")
    print("imports added:", missing or "已存在")
    print("intro updated:", "全页 18 段样例" in text)


if __name__ == "__main__":
    main()
