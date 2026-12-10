"""把 ch56 剩余 8 讲与运行器追加到讲次文件末尾（避免整体重写大文件）。"""

from pathlib import Path

TAIL = '''

@lesson(
    "014",
    "MCP 管理（一）",
    "MCP 是「让 AI 通过标准协议去调外部能力」：数据库、GitHub、浏览器、内部系统都包成一个 MCP Server，"
    "AI 只学一次协议就能接任意系统。管理上先看三件事：这个 Server 暴露了哪些工具、每个工具要什么参数、"
    "有没有副作用。有副作用的（下单、发消息、删数据）必须单独标记，后面讲「确认令牌」时要用到它。"
)
def l014_mcp_1():
    servers = [
        ("sqlite", ["query"], "只读"),
        ("github", ["create_issue", "list_prs"], "写：可回滚"),
        ("browser", ["goto", "click"], "无副作用"),
    ]
    print(f"{'Server':<10}{'工具数':<8}{'副作用':<12}")
    _rule()
    for name, tools, effect in servers:
        print(f"{name:<10}{len(tools):<8}{effect:<12}")
    print("结论：先标副作用，再谈能力。")


@lesson(
    "015",
    "MCP 管理（二）",
    "第二个管理动作是「权限收口」：同一个 Server 给不同角色只开必要的工具。测试工程师通常只需要读接口、"
    "跑查询、抓页面，不需要创建工单、改配置。收口的做法是白名单——默认全关，用到哪个开哪个，"
    "并在 Skill 里写明「这个角色只能调这三个工具」。白名单比黑名单可靠，因为新工具默认是被挡住的。"
)
def l015_mcp_2():
    all_tools = ["query", "export", "create_issue", "delete_row", "click"]
    role_allow = {"tester": {"query", "click"}, "qa_lead": {"query", "export", "click"}}
    for role, allow in role_allow.items():
        denied = [t for t in all_tools if t not in allow]
        print(f"{role:<9} 允许 {len(allow)} 个：{sorted(allow)}")
        print(f"{'':<9} 拒绝 {len(denied)} 个：{denied}")
    print("结论：默认全关，用到再开。")


@lesson(
    "016",
    "MCP 管理（三）",
    "第三个管理动作是「可观测」：每次工具调用都要留下一条记录——谁调的、调的哪个工具、参数是什么、"
    "返回了什么、耗时多久。没有这条记录，出了问题只能看聊天记录猜。记录里还要做脱敏：token、密码、"
    "手机号一律打码，否则日志本身成了泄漏源。课程的口径是「调用链可回放」，即拿记录能重跑出同样的结论。"
)
def l016_mcp_3():
    call = {"tool": "create_issue", "args": {"title": "登录偶发失败", "token": "ghp_xxx"},
            "ok": True, "ms": 412}
    masked = dict(call)
    masked["args"] = dict(call["args"])
    masked["args"]["token"] = "***"
    print("原始调用：", json.dumps(call, ensure_ascii=False))
    print("落库记录：", json.dumps(masked, ensure_ascii=False))
    print("结论：记录要能回放，且不能留明文凭据。")


@lesson(
    "017",
    "自定义智能体",
    "自定义智能体是「一条固定的作业流水线」：角色、可用工具、必填输入、产出格式、什么时候停，"
    "五样都定死。它和 Skill 的区别是：Skill 改的是「怎么做」，智能体定的是「谁来做、允许用什么」。"
    "课程强调「智能体不要太大」——一个智能体只接一段职能，超过五步就拆，因为步数越多，"
    "中途跑偏的概率越高，而人只有在能看到中间产物时才能及时叫停。"
)
def l017_custom_agent():
    profile = {"role": "接口用例生成器", "tools": ["query"], "input": ["抓包 JSON"],
               "output": "cases.md", "stop": "缺字段即停"}
    print(json.dumps(profile, ensure_ascii=False, indent=2))
    print("检查：步骤数 = 3（拆解 / 生成 / 自检），≤5 合格")


@lesson(
    "054",
    "文档 Skill（四）：把评审意见落成结构",
    "文档类 Skill 的第四个动作是「收敛评审意见」。同一条需求，评审会给你十几条意见，格式五花八门："
    "有必须改的、有建议的、有重复的、有互相冲突的。落结构就是把它们统一成三列：问题、影响、处置。"
    "处置只有三种——改、不改（写理由）、待定（写谁定、什么时候定）。这一步做完，文档才算能发出去。"
)
def l054_doc_skill_4():
    comments = ["导出没写编码", "建议加个进度条", "分页参数没写默认值", "导出要支持 CSV（与上条冲突）"]
    rows = []
    for i, text in enumerate(comments, 1):
        action = "改" if ("没写" in text or "没写默认" in text) else ("待定" if "冲突" in text else "不改")
        rows.append((i, text, action))
    print(f"{'#':<3}{'意见':<28}{'处置':<6}")
    _rule()
    for idx, text, action in rows:
        print(f"{idx:<3}{text:<28}{action:<6}")
    print(f"结论：{len(rows)} 条意见收敛成 3 类处置。")


@lesson(
    "055",
    "文档 Skill（五）：审核文档",
    "最后一个动作是「审」。审的是四件事：口径是否统一（同一个词只有一个意思）、数字是否有出处、"
    "范围是否写清（做什么、不做什么）、遗留项是否点名。四件事都能逐条打勾，文档才合格。"
    "课程把它做成清单而不是靠人记，因为清单可以交给别人复核，记忆不行。审完的结论只有两种：可发、退回整改。"
)
def l055_doc_skill_5():
    checks = {"口径统一": True, "数字有出处": True, "范围写清": True, "遗留项点名": False}
    missing = [k for k, v in checks.items() if not v]
    print(f"清单 {len(checks)} 项，通过 {len(checks) - len(missing)} 项")
    print(f"未通过：{missing}")
    print("结论：", "可发" if not missing else "退回整改")


@lesson(
    "3.1.1",
    "Skill（一）：基础认知",
    "Skill 是一份「可被 AI 反复执行的作业指导」，本质是结构化的上下文：它把「什么情况下用什么方法、"
    "产出什么、什么算失败」写成了固定契约。它和提示词的区别是「可复用、可评测、可版本化」；"
    "和工具的区别是「不含代码执行，只给方法与约束」。判断一个东西该不该做成 Skill，看两点："
    "是否会被重复调用、失败是否有明确判据。两点都成立才值得封装。"
)
def l0311_skill_basics():
    compare = [("提示词", "一次性的口头交代", "不可复用"),
               ("Skill", "结构化的作业指导", "可复用、可评测"),
               ("工具", "可执行的能力", "有副作用")]
    print(f"{'形态':<8}{'是什么':<22}{'关键差别':<16}")
    _rule()
    for name, what, diff in compare:
        print(f"{name:<8}{what:<22}{diff:<16}")
    print("结论：会重复 + 有失败判据 → 做成 Skill。")


@lesson(
    "3.1.2",
    "Skill（二）：原理与运行机制",
    "Skill 的运行分三步：加载（把 SKILL.md 与 references 读进上下文）、匹配（按触发描述决定是否启用）、"
    "执行（按步骤产出，遇阻按失败处理）。三个环节里最贵的是加载——正文越长，占用越多，能留给任务的越少。"
    "所以原理上有一条硬约束：正文只放「每次都要用的」，细节拆到 references 里按需读，这就是渐进披露。"
    "理解这一点，才知道为什么评分表里「篇幅经济性」占分。"
)
def l0312_skill_mechanism():
    cost = [("正文 300 行", 300 * 12), ("正文 120 行 + references 按需", 120 * 12 + 60 * 12)]
    print(f"{'加载方式':<34}{'常驻 token 估算':<16}")
    _rule()
    for name, tokens in cost:
        print(f"{name:<34}{tokens:<16}")
    saved = cost[0][1] - cost[1][1]
    print(f"结论：渐进披露省 {saved} token 的常驻占用。")


def main() -> None:
    for code, title, _body, fn_name in LESSONS:
        print(f"\\n== {code} {title} ==")
        globals()[fn_name]()


if __name__ == "__main__":
    main()
'''


def main() -> None:
    path = Path(__file__).resolve().parent.parent / "labs" / "ch56-tool-triangle" / "ch56_lessons_cases.py"
    path.write_text(path.read_text(encoding="utf-8").rstrip() + "\n" + TAIL, encoding="utf-8")
    print("appended", path, path.stat().st_size)


if __name__ == "__main__":
    main()
