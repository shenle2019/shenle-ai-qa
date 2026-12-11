"""ch64「上下文管理与 AI 测试工程化」十三讲的输出断言。"""

import ch64_lessons_cases as m


def run(capsys, fn):
    fn()
    return capsys.readouterr().out


def test_meta_shape():
    assert m.META["note"] == "ch64-context-engineering"
    assert m.META["h1"].startswith("第 64 章")
    assert len(m.META["selftest"]) == len(m.META["answers"]) == 5
    assert all(isinstance(item, tuple) and len(item) == 2 for item in m.META["faq"])
    assert all(isinstance(item, tuple) and len(item) == 2 for item in m.META["interview"])
    assert len(m.META["extend"]) == 4


def test_lesson_catalog():
    assert len(m.LESSONS) == 13
    assert [code for code, *_ in m.LESSONS] == [f"{n:04d}" for n in range(142, 155)]
    titles = [title for _, title, *_ in m.LESSONS]
    assert titles[0] == "上下文管理与多 Agent 协作体系"
    assert titles[-1] == "回归测试与团队协作场景的应用方法"
    assert not any(title[:1].isdigit() for title in titles)
    for _, _, body, _ in m.LESSONS:
        assert 250 <= len(body) <= 400
        assert ("华" + "测") not in body


def test_every_lesson_prints_something(capsys):
    for code, _, _, fn_name in m.LESSONS:
        getattr(m, fn_name)()
        lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
        assert lines, f"{code} 没有输出"
        assert len(lines) <= 15, f"{code} 输出 {len(lines)} 行"


def test_context_layers(capsys):
    out = run(capsys, m.l0142_context_and_multi_agent)
    assert "体系 3 层" in out
    assert "上下文层" in out and "工程层" in out
    assert "状态落在文件里" in out


def test_context_budget(capsys):
    out = run(capsys, m.l0143_what_is_context)
    assert "合计 14000" in out
    assert "与当前问题直接相关 3000（21%）" in out
    assert "历史对话" in out and "检索材料" in out


def test_recall_decay(capsys):
    out = run(capsys, m.l0144_why_manage_context)
    assert "92%" in out and "44%" in out
    assert "开始漏项" in out and "自相矛盾" in out


def test_manage_actions(capsys):
    out = run(capsys, m.l0145_how_to_manage_context)
    assert "9000 tokens → 切段投喂 + 存文件" in out
    assert "4200 tokens → 摘要成状态块" in out
    assert "300 tokens → 常驻" in out


def test_five_pains(capsys):
    out = run(capsys, m.l0146_five_pain_points)
    rows = [ln for ln in out.splitlines() if ln.strip()]
    assert len(rows) == 6
    assert "长需求读不完" in out and "多人不同步" in out


def test_log_shrink(capsys):
    out = run(capsys, m.l0147_practical_strategies)
    assert "原始日志 200 行 → 投喂 16 行，省略 184 行" in out
    assert "头部环境 5 行，关键字 1 条，尾部栈顶 10 行" in out
    assert "待澄清" in out


def test_trigger_timing(capsys):
    out = run(capsys, m.l0148_trigger_timing)
    assert "检查 5 条触发条件，命中 5 条" in out
    assert "结论互相矛盾" in out
    assert "先落盘状态" in out


def test_roles_and_boundaries(capsys):
    roles = run(capsys, m.l0149_division_of_labor)
    assert "主控" in roles and "diff + 日志" in roles
    guard = run(capsys, m.l0150_safety_boundary)
    assert "共 5 条边界，放行 1 条" in guard
    assert "拒绝  执行 · 改规则文件" in guard


def test_engineering_layers(capsys):
    layers = run(capsys, m.l0151_five_capability_layers)
    assert "度量改进" in layers and "误判率可统计" in layers
    chain = run(capsys, m.l0152_five_concepts_chain)
    assert "1. 需求文档 → Task Spec：传递 可判定条目" in chain
    assert "5. GRR 循环 → 回归集：传递 沉淀为资产" in chain
    scaffold = run(capsys, m.l0153_ai_test_scaffold)
    assert "共 5 项" in scaffold and "AGENTS.md" in scaffold
    regression = run(capsys, m.l0154_regression_and_teamwork)
    assert "环境：2 条" in regression and "产品：1 条" in regression
    assert "共 5 条失败" in regression
