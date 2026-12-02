"""ch41 配置与环境：${VAR} 展开、分层继承、脱敏、快照。

平台的配置只有一个来源：一个 YAML 管住「有哪些环境、每个环境什么地址、什么变量」。
环境之间靠继承（`common` + 覆盖）而不是复制；密钥走环境变量而不是写进文件；
快照存**脱敏后**的结构，用来回答「当时到底用的哪份配置」。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import config as cfg  # noqa: E402
from labs._shared.platform_kit import store  # noqa: E402

RAW = {
    "default_env": "local",
    "common": {
        "headers": {"X-Client": "platform-kit"},
        "variables": {"page_size": 20},
    },
    "envs": {
        "local": {
            "base_url": "${API_BASE:-http://127.0.0.1:8765}",
            "variables": {"db": "sqlite:///local.db", "page_size": 30},
            "headers": {"Authorization": "Bearer ${API_TOKEN:-tok-local-123456}"},
        },
        "staging": {
            "base_url": "${API_BASE:-https://staging.example.com}",
            "variables": {"page_size": 50},
            "headers": {"Authorization": "Bearer ${API_TOKEN}"},
        },
    },
}


def build(env: dict[str, str] | None = None) -> cfg.Config:
    return cfg.build_config(RAW, env=env or {})


def main() -> int:
    conf = build()
    local = conf.for_env("local")
    print("环境：", conf.default_env, "| 已定义：", sorted(conf.raw_envs))
    print("local.base_url：", local.base_url)
    print("local.headers：", json.dumps(local.headers, ensure_ascii=False))
    print("local.variables：", json.dumps(local.variables, ensure_ascii=False))
    print("合并后 page_size（local 覆盖 common 的 20）：", local.variables["page_size"])

    print("指纹：", conf.fingerprint())
    masked = conf.masked()
    print("脱敏后 local.headers：", json.dumps(masked["envs"]["local"]["headers"], ensure_ascii=False))

    with store.open_store(":memory:") as st:
        snap_id = cfg.save_snapshot(st, conf, project_id="p1", env_name="local")
        row = st.one("SELECT data_json FROM config_snapshots WHERE id=?", (snap_id,))
        print("快照：", snap_id, "| 含明文 token：", "tok-local-123456" in row["data_json"])

    try:
        cfg.build_config({"default_env": "local", "envs": {"local": {"variables": {}}}})
    except cfg.ConfigError as exc:
        print("缺 base_url：", exc)
    return 0


def test_default_value_used_when_env_absent() -> None:
    assert build().for_env("local").base_url == "http://127.0.0.1:8765"


def test_env_var_overrides_default() -> None:
    assert build({"API_BASE": "https://prod.example.com"}).for_env("local").base_url == "https://prod.example.com"


def test_headers_inherit_common() -> None:
    assert build().for_env("local").headers["X-Client"] == "platform-kit"


def test_other_env_is_lazy() -> None:
    """非默认环境在真正用到时才展开：本地没配 staging 的 token，不该在启动时就炸。"""
    import pytest

    with pytest.raises(cfg.ConfigError):
        build().for_env("staging")


def test_other_env_builds_when_secret_provided() -> None:
    staging = build({"API_TOKEN": "tok-staging-000000"}).for_env("staging")
    assert staging.variables["page_size"] == 50
    assert staging.headers["Authorization"].endswith("tok-staging-000000")


def test_missing_variable_raises_with_hint() -> None:
    import pytest

    with pytest.raises(cfg.ConfigError) as info:
        cfg.build_config(
            {"default_env": "x", "envs": {"x": {"base_url": "${NOPE_NOT_SET}"}}},
            env={},
        )
    assert "NOPE_NOT_SET" in str(info.value)


def test_required_base_url() -> None:
    import pytest

    with pytest.raises(cfg.ConfigError):
        cfg.build_config({"default_env": "x", "envs": {"x": {"variables": {}}}})


def test_fingerprint_stable_and_short() -> None:
    first = build().fingerprint()
    second = build().fingerprint()
    assert first == second and len(first) == 12


def test_fingerprint_changes_with_content() -> None:
    changed = build({"API_TOKEN": "another-token-999999"})
    assert changed.fingerprint() != build().fingerprint()


def test_masked_hides_token_value() -> None:
    data = json.dumps(build().masked(), ensure_ascii=False)
    assert "tok-local-123456" not in data


def test_mask_short_secret_fully() -> None:
    assert cfg.mask("abc") == "***"


def test_snapshot_persisted_masked() -> None:
    with store.open_store(":memory:") as st:
        snap_id = cfg.save_snapshot(st, build(), project_id="p1", env_name="local")
        payload = st.one("SELECT data_json FROM config_snapshots WHERE id=?", (snap_id,))["data_json"]
        assert "tok-local-123456" not in payload


def test_nested_expansion() -> None:
    conf = cfg.build_config(
        {"default_env": "x", "envs": {"x": {"base_url": "${A}", "variables": {"b": "${B}"}}}},
        env={"A": "https://a.example.com", "B": "${C}", "C": "deep"},
    )
    assert conf.for_env("x").variables["b"] == "deep"


def test_expand_depth_limit() -> None:
    import pytest

    with pytest.raises(cfg.ConfigError):
        cfg.expand("${A}", {"A": "${B}", "B": "${C}", "C": "${D}", "D": "${E}", "E": "${F}", "F": "${G}"})


if __name__ == "__main__":
    raise SystemExit(main())
