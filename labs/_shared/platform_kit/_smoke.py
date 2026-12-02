"""冒烟：platform_kit 的 store + config 能不能真跑（写完先自己跑一遍）。"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from _shared.platform_kit import open_store  # noqa: E402
from _shared.platform_kit.config import (  # noqa: E402
    ConfigError,
    build_config,
    expand,
    load_config,
    mask,
    save_snapshot,
)
from _shared.platform_kit.store import utcnow  # noqa: E402

CONFIG_YAML = """
default_env: local
common:
  headers:
    X-Client: shenle-platform-kit
  variables:
    page_size: 20
envs:
  local:
    base_url: http://127.0.0.1:8000
    variables:
      db_dsn: sqlite:///local.db
      api_token: ${TOKEN}
  staging:
    base_url: https://staging.example.com
    variables:
      api_token: ${TOKEN:-staging-placeholder}
settings:
  timeout_ms: 5000
  retry: 2
"""


def main() -> None:
    # 1) 配置：公共段继承 + ${VAR} 展开 + 默认值
    os.environ["TOKEN"] = "tok-live-123456"
    tmp = Path(tempfile.mkdtemp()) / "config.yaml"
    tmp.write_text(CONFIG_YAML, encoding="utf-8")
    cfg = load_config(tmp)
    local = cfg.for_env("local")
    print("[config] default_env =", cfg.default_env)
    print("[config] local.base_url =", local.base_url)
    print("[config] local.headers 继承 common =", local.headers)
    print("[config] local.variables =", local.variables)
    print("[config] staging 有 TOKEN 时也读真值 =", cfg.for_env("staging").variables["api_token"])
    print(
        "[config] staging 无 TOKEN 时走默认值 =",
        build_config(
            {
                "default_env": "local",
                "envs": {
                    "local": {"base_url": "http://x"},
                    "staging": {"base_url": "https://s", "variables": {"api_token": "${TOKEN:-staging-placeholder}"}},
                },
            },
            env={},
        ).for_env("staging").variables["api_token"],
    )
    print("[config] fingerprint =", cfg.fingerprint())
    print("[config] masked token =", mask(local.variables["api_token"]))
    print("[config] masked tree 里 token 已遮 =", cfg.masked()["envs"]["local"]["variables"]["api_token"])

    # 2) 变量缺省必须报错，不许静默变空串
    try:
        expand("${NOT_SET_ANYWHERE}", {"A": "1"})
    except ConfigError as exc:
        print("[config] 缺变量报错 =", exc)

    # 3) 嵌套展开
    print("[config] 嵌套展开 =", expand("${A}", {"A": "${B}", "B": "deep"}))

    # 4) 落库：项目 + 配置快照 + 审计
    store = open_store(":memory:")
    with store.tx() as conn:
        conn.execute(
            "INSERT INTO projects (id, name, owner, created_at) VALUES (?,?,?,?)",
            ("proj-1", "示例项目", "shenle", utcnow()),
        )
    snap_id = save_snapshot(store, cfg, project_id="proj-1")
    store.audit("shenle", "config.snapshot", snap_id, "local")
    print("[store] projects =", store.scalar("SELECT COUNT(*) FROM projects"))
    print("[store] snapshots =", store.scalar("SELECT COUNT(*) FROM config_snapshots"))
    print("[store] snapshot id =", snap_id)
    print("[store] audit rows =", store.scalar("SELECT COUNT(*) FROM audit_logs"))
    row = store.one("SELECT data_json FROM config_snapshots WHERE id=?", (snap_id,))
    print("[store] 快照里 token 是脱敏的 =", "tok-live-123456" not in row["data_json"])

    # 5) 外键与级联：删项目要连快照以外的子表一起走
    with store.tx() as conn:
        conn.execute(
            "INSERT INTO cases (id, project_id, name, steps_json, created_at) VALUES (?,?,?,?,?)",
            ("case-1", "proj-1", "登录成功", "[]", utcnow()),
        )
        conn.execute("DELETE FROM projects WHERE id='proj-1'")
    print("[store] 级联删 cases 后 =", store.scalar("SELECT COUNT(*) FROM cases"))
    store.close()

    # 6) build_config 的失败路径要能指到具体键
    try:
        build_config({"default_env": "local", "envs": {"local": {}}})
    except ConfigError as exc:
        print("[config] 缺 base_url 报错 =", exc)

    print("SMOKE_OK")


if __name__ == "__main__":
    main()
