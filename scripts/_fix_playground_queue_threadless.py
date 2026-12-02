"""把 playground 第 12 段（优先级队列）改成无线程版：Pyodide 不能起线程。

保留三件事：优先级排序、同优先级按投递顺序、状态机（queued -> passed）。
说明文字同步改成"浏览器里没有线程，这里用 heapq 把出队顺序演出来；真线程在本地 lab 里"。
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "site" / ".vitepress" / "theme" / "samples.ts"
PLAY = ROOT / "site" / "labs" / "playground.md"

NEW_CODE = '''import heapq


class Dispatcher:
    """进程内调度：优先级队列 + 状态机。

    优先级数字小的先跑；同优先级按投递顺序（自增序号兜底，不靠时间字符串）。
    浏览器里起不了线程，所以这里把"出队顺序"演出来，worker 换成同步 drain。
    """

    def __init__(self):
        self.heap = []
        self.status = {}
        self.order = []
        self._seq = 0

    def submit(self, name, priority):
        self._seq += 1
        self.status[name] = "queued"
        heapq.heappush(self.heap, (priority, self._seq, name))
        return name

    def run_pending(self):
        """同步排空：真实现里是 worker 线程循环取，这里为了可读性直接跑完。"""
        while self.heap:
            priority, _, name = heapq.heappop(self.heap)
            self.status[name] = "running"
            self.order.append(name)
            self.status[name] = "passed"
        return self


d = Dispatcher()
for name, priority in [("下单回归", 5), ("健康检查", 1), ("支付回归", 2)]:
    d.submit(name, priority)

print("投递：", " → ".join(f"{n}({p})" for n, p in [("下单回归", 5), ("健康检查", 1), ("支付回归", 2)]))
print("此时状态：", d.status)
d.run_pending()
print("实际执行顺序：", " → ".join(d.order))
print("结束状态：", d.status)
'''


def replace_sample(text: str) -> str:
    marker = "export const platformQueue = `"
    start = text.index(marker) + len(marker)
    end = text.index("`", start)
    return text[:start] + "\n" + NEW_CODE + text[end:]


def replace_md(text: str) -> str:
    start = text.index("## 12. 优先级队列：谁先跑")
    nxt = text.index("## 13.", start)
    block = text[start:nxt]
    new_block = block.replace(
        "计划一多就要排队：优先级队列决定谁先跑，worker 线程决定谁来跑。这段把两者接起来看结果。",
        "计划一多就要排队：优先级队列决定谁先跑。浏览器里起不了线程（Pyodide 单线程），"
        "所以这段用 `heapq` 把「出队顺序」演出来，worker 换成同步 drain；带线程的版本在 `labs/ch44-plans` 里真跑。",
    )
    return text[:start] + new_block + text[nxt:]


def main() -> None:
    s = SAMPLES.read_text(encoding="utf-8")
    SAMPLES.write_text(replace_sample(s), encoding="utf-8")
    p = PLAY.read_text(encoding="utf-8")
    PLAY.write_text(replace_md(p), encoding="utf-8")
    print("platformQueue -> thread-free; md 说明已改")


if __name__ == "__main__":
    main()
