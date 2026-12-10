"""修 ch55 · 2.5.5：让「推荐起点」的结论与算出来的数一致，而不是凭印象下结论。"""

from pathlib import Path

path = Path(__file__).resolve().parent.parent / "labs" / "ch55-collab-value" / "ch55_lessons_cases.py"
text = path.read_text(encoding="utf-8")

start = text.index('def l255_three_modes():')
end = text.index('# ---------------------------------------------------------------- 讲次数据')

NEW = '''def l255_three_modes():
    """2.5.5 协作模式设计：单点辅助 / 深度嵌入 / 全流程重构。"""

    modes = [
        ("单点辅助", "只在写用例时开 AI", 1.4, 0.18, 2),
        ("深度嵌入", "需求→用例→脚本→报告都过 AI", 2.8, 0.32, 6),
        ("全流程重构", "按 Agent 流水线重排角色与交接", 4.2, 0.45, 12),
    ]
    print("模式        覆盖范围                    产能倍数  返工率  落地周期(周)  稳态产出/周")
    for name, scope, speed, rework, weeks in modes:
        effective = speed * (1 - rework)
        print(f"{name:<10} {scope:<26} {speed:>6.1f} {rework:>7.0%} {weeks:>10} {effective:>12.2f}")

    fast = max(modes, key=lambda m: m[2] * (1 - m[3]) / m[4])
    print(f"\\n按「稳态产出 / 落地周数」排，见效最快的是「{fast[0]}」——但它 2 周就摸到天花板")

    print("\\n看边际收益（跳一档要付出什么）：")
    for prev, cur in zip(modes, modes[1:]):
        d_speed = cur[2] - prev[2]
        d_rework = cur[3] - prev[3]
        d_weeks = cur[4] - prev[4]
        print(f"  {prev[0]} → {cur[0]}：产能 +{d_speed:.1f} 倍，返工 +{d_rework:.0%}，"
              f"落地周期 +{d_weeks} 周")

    print("\\n结论：起步选「深度嵌入」——产能 +1.4 倍只换来返工 +14 个点；"
          "再跳到重构，产能同样 +1.4 倍，返工再多 13 个点、周期还翻倍")


'''

path.write_text(text[:start] + NEW + text[end:], encoding="utf-8")
print("l255 rewritten")
