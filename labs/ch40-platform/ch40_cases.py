"""ch40 的数据地基：项目表、权限、审计、schema 版本。

这一章只回答一个问题：**平台最先该建的那张表是什么，为什么不是「用例表」**。
答案是项目表——用例、接口、计划、报告全都挂在项目下，没有项目就没有隔离，
后面每个模块都会被迫自己造一套「归属」字段。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from labs._shared.platform_kit import store  # noqa: E402


def make_project(store_obj: store.Store, project_id: str, name: str, owner: str = "shenle") -> None:
    with store_obj.tx() as conn:
        conn.execute(
            "INSERT INTO projects (id, name, owner, created_at) VALUES (?,?,?,?)",
            (project_id, name, owner, store.utcnow()),
        )
        store_obj.audit(owner, "create", f"project:{project_id}", {"name": name})


def projects(store_obj: store.Store) -> list[dict]:
    return [dict(row) for row in store_obj.rows("SELECT id,name,owner FROM projects ORDER BY id")]


def rename_project(store_obj: store.Store, project_id: str, new_name: str, actor: str) -> None:
    """改名要留痕。审计是「能回放」的前提，不是可选项。"""
    with store_obj.tx() as conn:
        cur = conn.execute("UPDATE projects SET name=? WHERE id=?", (new_name, project_id))
        if cur.rowcount == 0:
            raise KeyError(f"没有这个项目：{project_id}")
        store_obj.audit(actor, "rename", f"project:{project_id}", {"to": new_name})


def audit_trail(store_obj: store.Store, target: str | None = None) -> list[dict]:
    sql = "SELECT actor, action, target, detail FROM audit_logs"
    params: tuple = ()
    if target:
        sql += " WHERE target=?"
        params = (target,)
    sql += " ORDER BY id"
    return [dict(row) for row in store_obj.rows(sql, params)]


def delete_project(store_obj: store.Store, project_id: str, actor: str = "shenle") -> None:
    """级联删除靠外键约束，不靠应用层手工删五张表。"""
    with store_obj.tx() as conn:
        conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
        store_obj.audit(actor, "delete", f"project:{project_id}", {})


def schema_version(store_obj: store.Store) -> int:
    row = store_obj.one("SELECT value FROM meta WHERE key='schema_version'")
    return int(row["value"]) if row else 0


def main() -> int:
    with store.open_store(":memory:") as st:
        make_project(st, "p1", "电商后台")
        make_project(st, "p2", "支付网关")
        print("项目：", json.dumps(projects(st), ensure_ascii=False))

        rename_project(st, "p1", "电商中台", actor="shenle")
        print("审计：", json.dumps(audit_trail(st, "project:p1"), ensure_ascii=False))

        with st.tx() as conn:
            conn.execute(
                "INSERT INTO cases (id, project_id, name, steps_json, created_at) VALUES (?,?,?,?,?)",
                ("c1", "p1", "登录", "[]", store.utcnow()),
            )
        delete_project(st, "p1")
        print("删项目后剩余项目：", len(projects(st)), "用例：", len(st.rows("SELECT id FROM cases")))
        print("schema：", schema_version(st))
    return 0


CASES = """
1. 空库启动：meta 里写 schema_version=1
2. 项目名唯一：同名插入抛 IntegrityError
3. 审计留痕：改名后 audit_logs 有 rename 一行
4. 审计 detail 是结构化 JSON（dict 直接传，存成字符串）
5. 级联删除：删项目把 cases 一起带走
6. 外键开启：插入指向不存在项目的用例直接失败
7. 删不存在的项目不报错但 rowcount=0（应用层决定是否提示）
8. 改名不存在的项目抛 KeyError
9. audit_trail 可按 target 过滤
10. schema_version 读得到整数
"""


def test_schema_version_is_one() -> None:
    with store.open_store(":memory:") as st:
        assert schema_version(st) == 1


def test_project_name_unique() -> None:
    import pytest

    with store.open_store(":memory:") as st:
        make_project(st, "p1", "同名")
        with pytest.raises(sqlite3.IntegrityError):
            make_project(st, "p2", "同名")


def test_audit_written_on_rename() -> None:
    with store.open_store(":memory:") as st:
        make_project(st, "p1", "旧名")
        rename_project(st, "p1", "新名", actor="qa")
        actions = [row["action"] for row in audit_trail(st, "project:p1")]
        assert actions == ["create", "rename"]


def test_audit_detail_accepts_dict() -> None:
    with store.open_store(":memory:") as st:
        make_project(st, "p1", "项目")
        detail = audit_trail(st, "project:p1")[0]["detail"]
        assert json.loads(detail)["name"] == "项目"


def test_cascade_delete_takes_cases() -> None:
    with store.open_store(":memory:") as st:
        make_project(st, "p1", "项目")
        with st.tx() as conn:
            conn.execute(
                "INSERT INTO cases (id, project_id, name, steps_json, created_at) VALUES (?,?,?,?,?)",
                ("c1", "p1", "登录", "[]", store.utcnow()),
            )
        delete_project(st, "p1")
        assert st.rows("SELECT id FROM cases") == []


def test_foreign_key_enforced() -> None:
    import pytest

    with store.open_store(":memory:") as st:
        with pytest.raises(sqlite3.IntegrityError):
            with st.tx() as conn:
                conn.execute(
                    "INSERT INTO cases (id, project_id, name, steps_json, created_at) VALUES (?,?,?,?,?)",
                    ("cx", "不存在的项目", "登录", "[]", store.utcnow()),
                )


def test_delete_missing_project_is_noop() -> None:
    with store.open_store(":memory:") as st:
        delete_project(st, "nope")
        assert projects(st) == []


def test_rename_missing_project_raises() -> None:
    import pytest

    with store.open_store(":memory:") as st:
        with pytest.raises(KeyError):
            rename_project(st, "nope", "新名", actor="qa")


def test_audit_trail_filter() -> None:
    with store.open_store(":memory:") as st:
        make_project(st, "p1", "A")
        make_project(st, "p2", "B")
        assert len(audit_trail(st, "project:p1")) == 1
        assert len(audit_trail(st)) == 2


def test_utcnow_shape() -> None:
    stamp = store.utcnow()
    assert stamp.endswith("Z") and len(stamp) == 20


if __name__ == "__main__":
    raise SystemExit(main())
