"""临时包装：ch61 同时存在两个同前缀目录/笔记时，把 glob 钉到 task-spec 再跑官方脚本。

用法：python scripts/_run_ch61_official.py check|build|sync
"""

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PIN_DIR = "ch61-task-spec"
PIN_NOTE = "ch61-task-spec.md"

SCRIPTS = {
    "check": "_check_lessons.py",
    "build": "_build_note_from_lessons.py",
    "sync": "_sync_chapter_title.py",
}


def load(name: str):
    path = ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_orig_glob = pathlib.Path.glob


def _glob(self, pattern):
    if pattern == "ch61-*" and self.name == "labs":
        return iter([self / PIN_DIR])
    if pattern == "ch61-*.md" and self.name == "notes":
        return iter([self / PIN_NOTE])
    return _orig_glob(self, pattern)


pathlib.Path.glob = _glob

command = sys.argv[1]
script = SCRIPTS[command]
sys.argv = [script, "ch61"]
load(script).main()
