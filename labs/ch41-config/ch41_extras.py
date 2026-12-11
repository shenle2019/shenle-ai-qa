"""第 41 章补充演示：占位符两种写法、合并顺序、脱敏边界、多环境对照。

只用标准库 + 仓库自带的 platform_kit，不连外网、不写磁盘（快照用内存库，
yaml 写进临时目录）。直接运行：

    .\\.venv\\Scripts\\python.exe labs\\ch41-config\\ch41_extras.py

四个演示各自打印真实结果，末尾统一断言；任何一条不成立就抛 AssertionError。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Windows 控制台默认编码不一定是 UTF-8；先固定输出，避免中文报错。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import config as cfg  # noqa: E402
from labs._shared.platform_kit import store  # noqa: E402

# ---------------------------------------------------------------- 演示 1：占位符


def demo_expand_forms() -> None:
    """`${VAR}` 与 `${VAR:-默认值}` 的取值规则，以及三个真实边界。"""
    print("== 1. ${VAR} 的两种写法 ==")
    env = {
        "API_BASE": "https://staging.example.com",
        "EMPTY": "",
        "A": "a-value",
        "B": "b-value",
    }
    cases = [
        ("${API_BASE}", "变量存在"),
        ("${MISSING:-http://127.0.0.1:8765}", "缺失 + 默认值"),
        ("${API_BASE:-http://127.0.0.1:8765}", "存在 + 默认值（默认值被忽略）"),
        ("${EMPTY:-fallback}", "存在但值为空串"),
        ("前缀-${A}-后缀", "字符串里嵌占位符"),
    ]
    for tpl, label in cases:
        print(f"  {label}： {tpl!r} -> {cfg.expand(tpl, env)!r}")

    # 边界 1：默认值只在「键不存在」时生效，空串仍按空串返回。
    assert cfg.expand("${EMPTY:-fallback}", env) == ""
    print("  边界①：EMPTY 存在且为 ''，没有走 fallback")
    empty_base = cfg.build_config(
        {"default_env": "x", "envs": {"x": {"base_url": "${EMPTY:-fallback}"}}},
        env={"EMPTY": ""},
    )
    print("  空串 base_url 也能过必填校验：", repr(empty_base.for_env("x").base_url))

    # 边界 2：正则的默认值分段是 [^}]*，嵌套写法 ${A:-${B}} 会先被截断。
    print("  边界② 嵌套默认 ${A:-${B}}（A 有值） ->", repr(cfg.expand("${A:-${B}}", env)))
    print("  边界② 嵌套默认 ${A:-${B}}（A 缺失） ->", repr(cfg.expand("${A:-${B}}", {"B": "b-value"})))

    # 边界 3：_depth 对 dict/list 也 +1，6 层纯结构（没有一个占位符）照样被拦。
    deep: dict = {"f": 1}
    for key in ("e", "d", "c", "b", "a"):
        deep = {key: deep}
    try:
        cfg.expand(deep, {})
    except cfg.ConfigError as exc:
        print(f"  边界③ 6 层纯结构（无占位符） -> {exc}")

    # 缺失且没有默认值：抛错，消息里带变量名和两种写法。
    try:
        cfg.expand("${NOPE_NOT_SET}", {})
    except cfg.ConfigError as exc:
        print(f"  缺失且无默认值 -> {exc}")

    # 递归走结构：字典、列表里的占位符都会被替换。
    payload = {
        "url": "${API_BASE}/orders",
        "tags": ["${A}", {"note": "${MISSING:-d}"}],
        "page_size": 20,
    }
    expanded = cfg.expand(payload, env)
    print("  递归展开 dict/list ->", json.dumps(expanded, ensure_ascii=False, sort_keys=True))
    assert expanded["tags"][1]["note"] == "d" and expanded["page_size"] == 20


# ---------------------------------------------------------------- 演示 2：合并


def demo_merge_order() -> None:
    """common 是底座、envs.<name> 是覆盖层；字典递归、列表与标量整体替换。"""
    print("== 2. common / envs 的合并顺序 ==")
    common = {
        "headers": {"X-Client": "platform-kit", "X-Trace": "on"},
        "variables": {"page_size": 20, "retries": [1, 2]},
        "timeout_ms": 3000,
    }
    staging = {
        "headers": {"X-Trace": "off"},
        "variables": {"page_size": 50},
    }
    merged = cfg.deep_merge(common, staging)
    print("  deep_merge(common, staging) ->", json.dumps(merged, ensure_ascii=False, sort_keys=True))
    print("  同名键 X-Trace：", merged["headers"]["X-Trace"], "| 未写的 X-Client：", merged["headers"]["X-Client"])
    print("  page_size：", merged["variables"]["page_size"], "| retries 原样：", merged["variables"]["retries"])
    assert merged["headers"]["X-Client"] == "platform-kit"
    assert merged["headers"]["X-Trace"] == "off"
    assert merged["variables"]["retries"] == [1, 2]

    # 列表不做逐项合并，整体替换——这是最容易想当然的一处。
    replaced = cfg.deep_merge(common, {"variables": {"retries": [9]}})
    print("  列表覆盖后 retries ->", replaced["variables"]["retries"], "（不是 [1, 2, 9]）")
    assert replaced["variables"]["retries"] == [9]

    # base_url 也可以只写在 common 里，环境段不写就继承。
    raw = {
        "default_env": "local",
        "common": {"base_url": "https://common.example.com", "headers": {"X-Client": "platform-kit"}},
        "envs": {"local": {}, "staging": {"base_url": "https://staging.example.com"}},
    }
    conf = cfg.build_config(raw, env={})
    print("  common 提供 base_url ->", conf.for_env("local").base_url)
    print("  环境段覆盖 base_url ->", conf.for_env("staging").base_url)
    assert conf.for_env("local").base_url == "https://common.example.com"
    assert conf.for_env("staging").base_url == "https://staging.example.com"


# ---------------------------------------------------------------- 演示 3：脱敏


def demo_mask_boundary() -> None:
    """按键名子串匹配 + 递归结构，看清 mask 会遮什么、不会遮什么。"""
    print("== 3. mask() 的边界 ==")
    hit = [key for key in ("password", "db_password", "API_KEY", "access_token", "token_count",
                           "tokenizer", "secretary", "authorization", "cookie", "credential",
                           "private_key") if cfg.is_secret_key(key)]
    miss = [key for key in ("monkey", "base_url", "username", "db_host", "pwd", "pass", "auth")
            if not cfg.is_secret_key(key)]
    print("  命中 SECRET_HINTS：", ", ".join(hit))
    print("  未命中：", ", ".join(miss))
    assert "token_count" in hit and "secretary" in hit and "monkey" not in hit

    for value in ("", "abc", "12345", "123456", "tok-local-123456"):
        print(f"  mask({value!r}) -> {cfg.mask(value)!r}")
    assert cfg.mask("12345") == "***" and cfg.mask("123456") == "12**56"

    node = {
        "base_url": "https://api.example.com",
        "headers": {"Authorization": "Bearer tok-local-123456"},
        "credentials": {"user": "qa", "api_key": "sk-live-123456"},
        "token": {"value": "abcdef123456", "note": "密钥名下面挂了对象"},
        "items": [{"password": "p@ssw0rd"}, "plain"],
    }
    masked = cfg.mask_tree(node)
    print("  脱敏后整棵树 ->", json.dumps(masked, ensure_ascii=False, sort_keys=True))
    print("  token 对象里的 value 仍是明文：", masked["token"]["value"] == "abcdef123456")
    print("  credentials.user 仍是明文：", masked["credentials"]["user"] == "qa")


# ---------------------------------------------------------------- 演示 4：多环境


YAML_TEXT = """\
default_env: local
defaults:
  headers:
    X-Client: platform-kit
  variables:
    page_size: 20
    retries: 2
envs:
  local:
    base_url: ${API_BASE:-http://127.0.0.1:8765}
    variables:
      db: sqlite:///local.db
    headers:
      Authorization: Bearer ${API_TOKEN:-tok-local-123456}
  staging:
    base_url: ${API_BASE:-https://staging.example.com}
    variables:
      db: postgres://staging/db
      page_size: 50
    headers:
      Authorization: Bearer ${API_TOKEN}
  prod:
    base_url: ${API_BASE:-https://api.example.com}
    variables:
      db: postgres://prod/db
      page_size: 100
    headers:
      Authorization: Bearer ${API_TOKEN}
"""


def _row(env_cfg: cfg.EnvConfig) -> dict:
    return {
        "base_url": env_cfg.base_url,
        "db": env_cfg.variables.get("db"),
        "page_size": env_cfg.variables.get("page_size"),
        "auth": cfg.mask(env_cfg.headers.get("Authorization", "")),
    }


def demo_env_diff() -> None:
    """同一份 yaml 跑 local / staging / prod：只该变哪几列。"""
    print("== 4. 同一份 yaml 在三个环境下的取值 ==")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "config.yaml"
        path.write_text(YAML_TEXT, encoding="utf-8")
        conf = cfg.load_config(path, env={"API_TOKEN": "tok-staging-000000"})
        raw = cfg.deep_merge({}, cfg.load_yaml(path))
        loaded_keys = sorted(raw)
    if "common" not in raw and "defaults" in raw:
        raw["common"] = raw.pop("defaults")

    print("  yaml 顶层键：", loaded_keys, "| load_config 后 common：", sorted(conf.common))
    print("  默认环境：", conf.default_env, "| 声明的环境：", sorted(conf.raw_envs))
    table = {name: _row(conf.for_env(name)) for name in ("local", "staging", "prod")}
    for name, row in table.items():
        print(f"  {name:<8}", json.dumps(row, ensure_ascii=False, sort_keys=True))

    # staging 与 prod 的差：base_url 的默认值、db、page_size 三列；
    # 相同的是 common 继承来的 X-Client 与 retries，以及同一份 yaml 的键集合。
    differing = [k for k in table["staging"] if table["staging"][k] != table["prod"][k]]
    print("  staging 与 prod 有差异的列：", differing)
    assert differing == ["base_url", "db", "page_size"]

    # 陷阱：三个环境都写 ${API_BASE} 时，一次 export 会把所有环境一起改掉。
    overridden = cfg.build_config(raw, env={"API_BASE": "https://prod.example.com",
                                            "API_TOKEN": "tok-staging-000000"})
    print("  设置 API_BASE 后 staging.base_url ->", overridden.for_env("staging").base_url)
    print("  设置 API_BASE 后 prod.base_url    ->", overridden.for_env("prod").base_url)
    assert overridden.for_env("staging").base_url == "https://prod.example.com"

    # 全环境体检：all_envs() 会把每个环境都展开，缺变量就抛错。
    try:
        cfg.build_config(raw, env={}).all_envs()
    except cfg.ConfigError as exc:
        print("  all_envs() 缺 API_TOKEN ->", exc)

    print("  指纹（默认 local）：", conf.fingerprint())
    print("  local 环境下 masked() 覆盖的环境：", sorted(conf.masked()["envs"]))

    # 指纹只覆盖默认环境：只改 prod，指纹不变；把 default_env 换成 prod，指纹才变。
    same_default = cfg.build_config(raw, env={"API_TOKEN": "tok-staging-000000"})
    prod_changed = json.loads(json.dumps(raw))
    prod_changed["envs"]["prod"]["variables"]["page_size"] = 999
    changed_only_prod = cfg.build_config(prod_changed, env={"API_TOKEN": "tok-staging-000000"})
    prod_as_default = json.loads(json.dumps(prod_changed))
    prod_as_default["default_env"] = "prod"
    changed_default = cfg.build_config(prod_as_default, env={"API_TOKEN": "tok-prod-000000"})
    print("  只改 prod -> 指纹是否变化：", changed_only_prod.fingerprint() != same_default.fingerprint())
    print("  把默认环境换成 prod -> 指纹：", changed_default.fingerprint(), "（与 local 不同）")
    assert changed_only_prod.fingerprint() == same_default.fingerprint()
    assert changed_default.fingerprint() != same_default.fingerprint()

    # 快照的 env 列由调用方给，payload 却固定取默认环境——两者可以不一致。
    with store.open_store(":memory:") as st:
        snap_id = cfg.save_snapshot(st, conf, project_id="p1", env_name="staging")
        row = st.one("SELECT env, data_json FROM config_snapshots WHERE id=?", (snap_id,))
        payload = json.loads(row["data_json"])
        print("  快照 env 列：", row["env"], "| payload 里的环境：", sorted(payload["envs"]))
        print("  payload 里 local.base_url：", payload["envs"]["local"]["base_url"])
        assert row["env"] == "staging" and sorted(payload["envs"]) == ["local"]


def main() -> None:
    demo_expand_forms()
    print()
    demo_merge_order()
    print()
    demo_mask_boundary()
    print()
    demo_env_diff()
    print()
    print("== 汇总：4 个演示全部通过（写法 / 合并 / 脱敏 / 多环境） ==")


if __name__ == "__main__":
    main()
