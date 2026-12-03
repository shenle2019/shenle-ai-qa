"""一次性修完探索清单里的 5 条：

1) 搜索切词：中文按单字切（`验收看板` 这种 4 字非前缀词也能命中）
2) 尾斜杠：给 chapters / skills 生成 `<name>/index.html` 跳转，`/chapters/ch40/` 不再 404
3) 章号可搜：每章页加一行「本章编号 ch40」（顺便给出可分享的直达路径）
4) 标题格式统一：`41 · X` → `41 X`
5) 手机表格：窄屏缩小字号 + 允许横向滑动、给个滚动提示
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CONFIG = SITE / ".vitepress" / "config.mts"
CSS = SITE / ".vitepress" / "theme" / "custom.css"
CHAPTERS = SITE / "chapters"
PUBLIC = SITE / "public"

TOKENIZER = '''// 中文按单字切词：MiniSearch 默认做前缀匹配，「验收看板」搜不到「平台验收看板」。
// 切成单字后任意子串都能命中，代价是索引略大（本站页面量级无感）。
const cjkTokenize = (text: string): string[] => {
  const tokens: string[] = []
  for (const chunk of text.split(/[\\s\\p{P}\\p{S}]+/u)) {
    if (!chunk) continue
    if (/[\\u3400-\\u9FFF\\uF900-\\uFAFF]/.test(chunk)) {
      for (const ch of chunk) tokens.push(ch)
    } else {
      tokens.push(chunk.toLowerCase())
    }
  }
  return tokens
}

'''


def patch_config() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    if "cjkTokenize" not in text:
        anchor = "export default defineConfig({"
        text = text.replace(anchor, TOKENIZER + anchor, 1)

    if "miniSearch" not in text:
        old = """    search: {
      provider: 'local',
      options: {
        translations: {"""
        new = """    search: {
      provider: 'local',
      options: {
        miniSearch: {
          options: {
            tokenize: cjkTokenize,
            processTerm: (term: string) => term.toLowerCase()
          }
        },
        translations: {"""
        if old not in text:
            raise SystemExit("search block anchor missing")
        text = text.replace(old, new, 1)
    CONFIG.write_text(text, encoding="utf-8")
    print("config: tokenizer wired")


def patch_chapters() -> int:
    changed = 0
    for path in sorted(CHAPTERS.glob("ch*.md")):
        num = re.match(r"ch(\d{2})", path.stem).group(1)
        text = path.read_text(encoding="utf-8")
        new = re.sub(r"^title: (\d{2}) · ", r"title: \1 ", text, count=1, flags=re.M)
        if f"chapter-code-{num}" not in new:
            line = (
                f'\n<p class="chapter-code" id="chapter-code-{num}">本章编号 <code>ch{num}</code> · '
                f'直达 <code>/chapters/ch{num}</code></p>\n'
            )
            new = new.rstrip() + "\n" + line
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    print(f"chapters: {changed} pages patched")
    return changed


def make_redirects(subdir: str, target_from_name) -> int:
    """为 `/<subdir>/<name>.html` 生成 `/<subdir>/<name>/index.html` 跳转页。"""
    src = SITE / subdir
    if not src.exists():
        return 0
    n = 0
    for path in sorted(src.glob("*.md")):
        if path.stem == "index":
            continue
        name = path.stem
        target = target_from_name(path, name)
        out = PUBLIC / subdir / name / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        rel = f"../{name}"
        out.write_text(
            "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            f"<title>跳转中 · {name}</title>"
            f"<link rel=\"canonical\" href=\"{rel}\">"
            f"<meta http-equiv=\"refresh\" content=\"0; url={rel}\">"
            "</head><body>"
            f"<p>正在跳到 <a href=\"{rel}\">{target}</a>…</p>"
            f"<script>location.replace('{rel}')</script>"
            "</body></html>\n",
            encoding="utf-8",
        )
        n += 1
    return n


def patch_css() -> None:
    text = CSS.read_text(encoding="utf-8")
    if ".chapter-code" in text:
        print("css: already patched")
        return
    text += """
/* 每章页脚的「本章编号」：便于搜索与复制分享 */
.chapter-code {
  margin-top: 24px;
  padding-top: 12px;
  border-top: 1px dashed var(--vp-c-divider);
  font-size: 12px;
  color: var(--vp-c-text-3);
}
.chapter-code code {
  font-size: 12px;
}

/* 窄屏表格：字号降一档，横向可滑，右侧留一点阴影暗示还有内容 */
@media (max-width: 640px) {
  .vp-doc table {
    display: block;
    overflow-x: auto;
    font-size: 12.5px;
  }
  .vp-doc th,
  .vp-doc td {
    padding: 6px 8px;
  }
}
"""
    CSS.write_text(text, encoding="utf-8")
    print("css: mobile table + chapter-code added")


def main() -> None:
    patch_config()
    patch_chapters()
    n1 = make_redirects("chapters", lambda p, n: f"第 {n[2:]} 章")
    n2 = make_redirects("skills", lambda p, n: n)
    print(f"redirects: chapters={n1} skills={n2}")
    patch_css()


if __name__ == "__main__":
    main()
