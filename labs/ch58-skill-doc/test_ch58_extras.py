"""ch58 扩写实验的断言测试：frontmatter 边界、触发匹配、漂移检测。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("ch58_extras.py")


def load_module():
    spec = importlib.util.spec_from_file_location("ch58_extras", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()
DESC = "当用户要按 GB/T 模板审核国标文档时使用；产物是一份差异清单。"


def test_valid_frontmatter_passes():
    errors, warnings = MODULE.validate_frontmatter({"name": "doc-gbt-review", "description": DESC})
    assert errors == [] and warnings == []


def test_missing_description_is_error():
    errors, _ = MODULE.validate_frontmatter({"name": "doc-gbt-review"})
    assert errors and "缺必填字段 description" in errors[0]


def test_unknown_field_is_warning_only():
    errors, warnings = MODULE.validate_frontmatter(
        {"name": "doc-gbt-review", "description": DESC, "trigger": "国标"}
    )
    assert errors == []
    assert warnings and "未知字段 trigger" in warnings[0]


def test_description_length_boundary():
    base = {"name": "doc-gbt-review"}
    assert MODULE.validate_frontmatter({**base, "description": "国" * 1024})[0] == []
    errors, _ = MODULE.validate_frontmatter({**base, "description": "国" * 1025})
    assert errors and "description 超长" in errors[0]


def test_name_rules():
    assert MODULE.validate_frontmatter({"name": "a" * 65, "description": DESC})[0]
    assert "name 不合规" in MODULE.validate_frontmatter({"name": "Doc-GBT", "description": DESC})[0][0]


def test_trigger_variant_hits_all_and_never_misfires():
    hits = sum(1 for req, exp in MODULE.REQUESTS if exp and MODULE.matches(req, MODULE.KEYWORDS["触发版"]))
    false = sum(1 for req, exp in MODULE.REQUESTS if not exp and MODULE.matches(req, MODULE.KEYWORDS["触发版"]))
    assert (hits, false) == (3, 0)


def test_vague_variant_both_misses_and_misfires():
    hits = sum(1 for req, exp in MODULE.REQUESTS if exp and MODULE.matches(req, MODULE.KEYWORDS["泛化版"]))
    false = sum(1 for req, exp in MODULE.REQUESTS if not exp and MODULE.matches(req, MODULE.KEYWORDS["泛化版"]))
    assert (hits, false) == (2, 1)


def test_cn_to_int_and_scan():
    assert MODULE.cn_to_int("十二") == 12
    assert MODULE.cn_to_int("二十") == 20
    assert MODULE.cn_to_int("四") == 4
    doc = "十二项原则分成四组，常见坑 8 条。"
    assert len(MODULE.scan_facts(doc)) == 3


def test_drift_detected_when_code_moves_ahead():
    doc = "十二项原则分成四组，常见坑 8 条。"
    drift = MODULE.check_drift(doc, {"原则数": 14, "分组数": 4, "坑数": 8})
    assert drift == [("原则数", 12, 14)]
