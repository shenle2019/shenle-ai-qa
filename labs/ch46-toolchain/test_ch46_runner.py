# -*- coding: utf-8 -*-
"""ch46 测试计划执行器（runner）的自检：规约里每条关键规则都要有测试锁住。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

import ch46_runner as runner

PROJECT = Path(__file__).resolve().parent / "examples" / "project_data"
PLAN = "plan-api-demo"


def fake_client(status=200, payload=None, text=None):
    """记录调用并返回固定响应的假客户端。"""
    calls: list[tuple] = []
    body = payload if payload is not None else {"data": {"token": "fake-token", "nickname": "user_1234"}}

    def _client(method, url, headers, data):
        calls.append((method, url, dict(headers), data))
        return status, body, text if text is not None else "{}"

    _client.calls = calls  # type: ignore[attr-defined]
    return _client


# ---------------------------------------------------------------- 基础件


def test_help_talks_about_scope_and_exit_codes():
    text = runner.build_parser().format_help()
    assert "实现范围" in text
    assert "--dry-run" in text
    assert "web/app" in text


def test_render_whole_placeholder_keeps_type():
    resolve = lambda name: {"n": 3}[name]  # noqa: E731
    assert runner.render("{{n}}", resolve) == 3
    assert runner.render("id-{{n}}", resolve) == "id-3"
    assert runner.render("no placeholder", resolve) == "no placeholder"


def test_pick_json_reads_nested_and_list():
    data = {"data": {"items": [{"id": 7}]}}
    assert runner.pick_json(data, "$.data.items[0].id") == 7
    with pytest.raises(runner.RunnerError, match="取不到字段"):
        runner.pick_json(data, "$.data.missing")


def test_missing_env_file_is_config_error(tmp_path):
    with pytest.raises(runner.RunnerError, match="找不到文件"):
        runner.load_env(tmp_path, "不存在")


def test_case_lookup_by_case_id_not_filename():
    case = runner.find_case(PROJECT, "api", "a1b2c3d4e5f647899aabbccddeeff001")
    assert case["case_name"] == "正常登录"
    assert case["__path__"].endswith("正常登录.yaml")


def test_unknown_case_id_lists_directory():
    with pytest.raises(runner.RunnerError, match="按 case_id 匹配"):
        runner.find_case(PROJECT, "api", "no-such-id")


def test_dynamic_function_reads_meta_and_runs():
    meta, execute = runner.load_dynamic_function(PROJECT, "generate_nickname")
    assert meta["function_code"] == "generate_nickname"
    assert meta["outputs"][0]["name"] == "新昵称"
    assert execute(prefix="qa")["new_nickname"].startswith("qa_")


def test_disabled_dynamic_function_fails_task():
    with pytest.raises(runner.TaskError, match="enabled"):
        runner.load_dynamic_function(PROJECT, "disabled_fn")


# ---------------------------------------------------------------- 变量优先级


def test_variable_priority_pool_beats_task_beats_case_beats_env():
    pool = runner.VarPool({"x": "pool"})
    r = runner.Runner(PROJECT)
    task_inputs = {"x": "task", "y": "task-y"}
    case_inputs = {"y": "case-y", "z": "case-z"}
    env = {"z": "env-z", "w": "env-w"}

    resolve = r.resolve_factory(pool, task_inputs, case_inputs, env)
    assert resolve("x") == "pool"
    assert resolve("y") == "task-y"
    assert resolve("z") == "case-z"
    assert resolve("w") == "env-w"


def test_unbound_variable_names_the_placeholder():
    r = runner.Runner(PROJECT)
    resolve = r.resolve_factory(runner.VarPool(), {}, {}, {})
    with pytest.raises(runner.RunnerError, match=r"变量未绑定：\{\{谁\}\}"):
        resolve("谁")


# ---------------------------------------------------------------- 端到端


def test_full_plan_runs_and_writes_report(tmp_path):
    project = tmp_path / "proj"
    shutil.copytree(PROJECT, project)
    client = fake_client()
    result = runner.Runner(project, client=client).run(PLAN)

    assert result["status"] == "pass"
    assert [t["status"] for f in result["flows"] for t in f["tasks"]] == ["pass"] * 3
    # 登录 token 从响应抽出来，喂给了下一步的 Authorization
    nickname_call = client.calls[-1]
    assert nickname_call[2]["Authorization"] == "Bearer fake-token"
    # 动态函数产出的昵称被写进 body
    assert nickname_call[3]["nickname"].startswith("user_")
    assert result["variables"]["登录Token"] == "fake-token"
    report_path = Path(result["report_path"])
    assert report_path.exists()
    saved = yaml.safe_load(report_path.read_text(encoding="utf-8"))
    assert saved["plan_id"] == PLAN
    assert saved["status"] == "pass"
    assert "started_at" in saved and "finished_at" in saved


def test_one_failure_aborts_remaining_tasks(tmp_path):
    project = tmp_path / "proj"
    shutil.copytree(PROJECT, project)
    client = fake_client(status=401, payload={"message": "token 无效"})
    result = runner.Runner(project, client=client).run(PLAN)

    tasks = result["flows"][0]["tasks"]
    assert result["status"] == "fail"
    assert tasks[0]["status"] == "pass"
    assert tasks[1]["status"] == "fail"
    assert "expected status 200, got 401" in tasks[1]["error"]
    assert len(tasks) == 2, "serial 下第二个任务失败后不该再跑第三个"
    assert len(client.calls) == 1


def test_dry_run_needs_no_network_and_writes_no_report(tmp_path, capsys):
    project = tmp_path / "proj"
    shutil.copytree(
        PROJECT,
        project,
        ignore=shutil.ignore_patterns("result-*.yaml"),
    )
    plan_dir = project / runner.PLAN_DIR / PLAN
    before = set(plan_dir.glob("result-*.yaml"))
    called = fake_client()
    result = runner.Runner(project, client=called, dry_run=True).run(PLAN)

    assert result["status"] == "pass"
    assert called.calls == []
    assert set(plan_dir.glob("result-*.yaml")) == before, "dry-run 不该写报告"
    assert "[DRY]" in capsys.readouterr().out


def test_web_task_is_refused_with_pointer_to_cli(tmp_path):
    project = tmp_path / "proj"
    shutil.copytree(PROJECT, project)
    flow = project / runner.FLOW_DIR / "flow-login.yaml"
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    data["case_flows"][0]["tasks"] = [{"title": "网页登录", "type": "web", "source_id": "x"}]
    flow.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    result = runner.Runner(project, client=fake_client()).run(PLAN)
    error = result["flows"][0]["tasks"][0]["error"]
    assert "shenle-web-cli" in error
    assert result["status"] == "fail"


def test_missing_environment_key_is_runner_error(tmp_path):
    project = tmp_path / "proj"
    shutil.copytree(PROJECT, project)
    meta_path = project / runner.PLAN_DIR / PLAN / "meta.yaml"
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
    meta.pop("environmentKey")
    meta_path.write_text(yaml.safe_dump(meta, allow_unicode=True), encoding="utf-8")
    with pytest.raises(runner.RunnerError, match="environmentKey"):
        runner.Runner(project).run(PLAN)


# ---------------------------------------------------------------- 退出码


def test_exit_codes(tmp_path, capsys):
    project = tmp_path / "proj"
    shutil.copytree(PROJECT, project)

    # 0：dry-run 不联网也能验通路径
    assert runner.main(["--project", str(project), "--plan", PLAN, "--dry-run"]) == runner.EXIT_OK
    # 2：计划目录不存在属于配置错误
    assert runner.main(["--project", str(project), "--plan", "plan-不存在"]) == runner.EXIT_CONFIG
    assert "[CONFIG]" in capsys.readouterr().err

    # 1：有用例失败
    bad = runner.Runner(project, client=fake_client(status=500))
    assert bad.run(PLAN)["status"] == "fail"
