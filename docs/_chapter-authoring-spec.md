# 第八阶段补章：写作规格（给执行者）

目标：把 `notes/chXX-*.md` 与 `labs/chXX-*/` 按「课程原话逐讲」重写，口径与已完成的 ch55–ch58 完全一致。
新增章节：ch59–ch66（课程讲次见 `docs/_lesson-plan.md`）。

## 硬约束

1. **每讲一个小节**，h2 标题必须是课程原话（去掉「1.」这类序号前缀），取自 `docs/_video_titles.txt` 与
   `D:\huaceedu\华测AI\AI协作模式与质量工程方法论` 的模块清单；**站点与笔记里不能出现「华测」二字**
   （改述为「课程」「课件」「教育行业 SaaS」等）。
2. **正文 250–400 字**（中文字符数），必须是可判定的技术内容，不写「本章介绍……」这类空话。
3. **每讲一个能跑的示例**：纯标准库，禁止网络，禁止第三方依赖；输出 1–15 行，必须真跑过。
4. 每章末尾五段固定：`## 本章实操`（附真跑命令）、`## 自测`（5 题）、`## 附：自测答案`、`## 学生常问`（5 问）、
   `## 面试题`（5 问带答案）、`## 延伸知识`（4 条）、`## 来源`。
5. 数字必须与代码一致：正文里出现的数（几条规则、多少行、百分比）都要能从同名函数输出里复现。

## 文件结构（照抄 ch57/ch58）

`labs/chXX-*/chXX_lessons_cases.py`：

```python
from __future__ import annotations

LESSONS: list[tuple[str, str, str, str]] = []


def lesson(code: str, title: str, body: str):
    def wrap(fn):
        LESSONS.append((code, title, body, fn.__name__))
        return fn

    return wrap


@lesson("0090", "课程原话标题", "250–400 字正文……")
def l0090_something():
    print("真实输出")


META: dict[str, object] = {}
META.update({
    "note": "notes/chXX-name.md",
    "h1": "第 XX 章 · 标题",
    "lead": "一句导语",
    "drill_lead": "本章实验都在 `labs/chXX-.../`：",
    "drill": ["python labs/chXX-.../chXX_lessons_cases.py"],
    "selftest": ["题 1", ...],
    "answers": ["答 1", ...],
    "faq": ["Q: ...\n\nA: ...", ...],
    "interview": ["Q: ...\n\nA: ...", ...],
    "extend": ["延伸 1", ...],
    "source": ["课程模块 X 第 N 讲", ...],
})
```

`labs/chXX-*/test_chXX_*.py`：5–10 条断言（pytest），覆盖该章关键函数，形如

```python
from chXX_lessons_cases import l0090_something  # noqa: E402

def test_x(capsys):
    l0090_something()
    assert "关键字" in capsys.readouterr().out
```

（`labs/conftest.py` 的 `pythonpath` 已包含 labs 子目录，直接 import 模块名即可。）

## 执行顺序（每章 6 步）

1. 写 `chXX_lessons_cases.py`（含 META）。
2. `python scripts/_check_lessons.py chXX` —— 目标「正文越界: 无 / 空输出: 无」。
   越界就在 `scripts/_chXX_extras.py` 里用 `apply_body_extras("chXX", {code: "追加两句"})` 补，
   每轮加 60–120 字，直到全部进区间。
3. 写测试 → `python -m pytest labs/chXX-* -q` 必须全绿。
4. `python scripts/_build_note_from_lessons.py chXX` 生成 `notes/`。
5. `python scripts/_sync_chapter_title.py chXX` 同步站点标题与侧栏。
6. 报告：讲次数、正文区间、笔记行数、测试数、真跑输出首行。

## 参考实现

- `labs/ch57-cli-toolchain/ch57_lessons_cases.py`（15 讲：讲次 + META 写法）
- `labs/ch58-case-pipeline/ch58_lessons_cases.py`
- `notes/ch57-cli-toolchain.md`（成稿样式）

## 禁止

- 不改 `site/.vitepress/config.mts` 的侧栏结构（只允许 `_sync_chapter_title.py` 改标题文本）。
- 不引入 `dataclass`（builder 用 `sys.modules` 装载模块，函数内 dataclass 会炸）。
- 不用 PowerShell 内联 `python -c "…"`（引号必炸），一律写 `.py` 文件。
- 不写「本章将介绍」「让我们」这类过渡句。
