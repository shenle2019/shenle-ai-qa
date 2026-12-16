"""perf_runner：按路径加载生成的 Locustfile（供 run_demo 与集成测试共用）。"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def load_locustfile(path: str | Path):
    """按文件路径加载 Locustfile，返回 module（不启动任何东西）。"""
    path = Path(path)
    spec = importlib.util.spec_from_file_location("perf_locustfile_under_test", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 Locustfile: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
