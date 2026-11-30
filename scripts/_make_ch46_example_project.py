# -*- coding: utf-8 -*-
"""生成 ch46 的示例项目（AIQE 目录结构），供 runner 真跑。

目录结构与 SKILL.md 的「前置」一致：
  AI-自动化测试计划 / AI-自动化测试编排 / AI-自动化测试用例 / AI-动态函数管理 / AI-环境变量
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "labs" / "ch46-toolchain" / "examples" / "project_data"

ENV = """\
# 示例环境：把 api_project_url 指到本地 demo 服务（scripts/ch46_demo_server.py 起的端口）
api_project_url: http://127.0.0.1:8765
test_username: "15000000000"
test_password: "123456"
"""

META = """\
plan_id: plan-api-demo
environmentKey: 示例-测试
executionStrategy: serial
flows:
  - sourceFlowId: flow-login-001
    sourceFlowFile: flow-login.yaml
"""

FLOW = """\
case_flows:
  - name: 登录并改昵称
    tasks:
      - title: 生成昵称
        type: dynamic-function
        source_id: generate_nickname
        input_datas:
          - name: prefix
            value: user
        output_datas:
          - name: 新昵称
            value: new_nickname
      - title: 正常登录
        type: api
        source_id: a1b2c3d4e5f647899aabbccddeeff001
        input_datas:
          - name: 正确账号
            value: "{{test_username}}"
          - name: 正确密码
            value: "{{test_password}}"
        output_datas:
          - name: 登录Token
            value: $.data.token
      - title: 更新昵称
        type: api
        source_id: c3d4e5f64789aabbccddeeff001ab12
        input_datas:
          - name: 登录Token
            value: "{{登录Token}}"
          - name: 新昵称
            value: "{{新昵称}}"
"""

LOGIN_CASE = """\
case_id: a1b2c3d4e5f647899aabbccddeeff001
case_name: 正常登录
case_content:
  request:
    url: "{{api_project_url}}/user/login"
    method: POST
    headers:
      Content-Type: application/json
    body:
      username: "{{正确账号}}"
      password: "{{正确密码}}"
input_datas:
  - name: 正确账号
    value: "15000000000"
  - name: 正确密码
    value: "123456"
output_datas:
  - name: 登录Token
    value: $.data.token
expected:
  - status: 200
  - json_path: $.data.token
    non_empty: true
"""

NICK_CASE = """\
case_id: c3d4e5f64789aabbccddeeff001ab12
case_name: 更新昵称
case_content:
  request:
    url: "{{api_project_url}}/user/nickname"
    method: POST
    headers:
      Content-Type: application/json
      Authorization: "Bearer {{登录Token}}"
    body:
      nickname: "{{新昵称}}"
input_datas:
  - name: 登录Token
    value: "stale-token"
  - name: 新昵称
    value: "stale-nick"
output_datas:
  - name: 最终昵称
    value: $.data.nickname
expected:
  - status: 200
"""

NICK_FN = '''\
# AIQE_DYNAMIC_FUNCTION_META {"function_code": "generate_nickname", "function_type": "通用工具", "function_name": "生成昵称", "enabled": true, "params": ["prefix"], "outputs": [{"key": "new_nickname", "name": "新昵称"}]}
"""按前缀造一个唯一昵称，模拟「动态函数」这类临时补位脚本。"""

import random


def execute(prefix: str = "user", **_: object) -> dict:
    return {"new_nickname": f"{prefix}_{random.randint(1000, 9999)}"}
'''

BROKEN_FN = '''\
# AIQE_DYNAMIC_FUNCTION_META {"function_code": "disabled_fn", "function_type": "通用工具", "function_name": "被停用的函数", "enabled": false, "params": [], "outputs": []}
"""enabled=false：runner 应当直接判失败，而不是硬跑。"""


def execute(**_: object) -> dict:
    return {}
'''


def main() -> None:
    files = {
        "AI-环境变量/示例-测试/env_var.yaml": ENV,
        "AI-自动化测试计划/plan-api-demo/meta.yaml": META,
        "AI-自动化测试编排/flow-login.yaml": FLOW,
        "AI-自动化测试用例/api/user/正常登录.yaml": LOGIN_CASE,
        "AI-自动化测试用例/api/user/更新昵称.yaml": NICK_CASE,
        "AI-动态函数管理/通用工具/generate_nickname.py": NICK_FN,
        "AI-动态函数管理/通用工具/disabled_fn.py": BROKEN_FN,
    }
    for rel, text in files.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print("wrote", path.relative_to(ROOT.parent.parent.parent))


if __name__ == "__main__":
    main()
