from pathlib import Path

p = Path(__file__).resolve().parent.parent / "labs" / "ch61-grr-loop" / "ch61_cases.py"
text = p.read_text(encoding="utf-8")

old = '''    round: int
    score: float
    issues: list[str] = field(default_factory=list)
'''
new = '''    round: int
    score: float
    issues: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        # 拷一份：外面那份 list 后面怎么改，都不该影响已经记录的这一轮
        self.issues = list(self.issues)
'''
assert old in text
p.write_text(text.replace(old, new), encoding="utf-8")
print("patched Attempt copy")
