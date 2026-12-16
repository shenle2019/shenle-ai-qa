---
title: shenle-locust-scenario 单跑记录
---

# shenle-locust-scenario 单跑记录

> 分组：**性能压测**　手册：[shenle-locust-scenario](/kb/skills/locust-scenario)

## 环境

- 仓库：`shenle-ai-qa`，虚拟环境 `.venv`（Python 3.11.9）
- 技能：`.claude/skills/` 下已注册；可安装的命令用 `pip install -e --no-deps` 注册为控制台脚本

## 本次调用

```bash
python .claude/skills/shenle-locust-scenario/scripts/check_scenario.py labs/perf-02-scenario/scenarios/step.yaml
```

## 真实输出

```text
（该技能无独立命令，由 Agent 按 SKILL.md 调用）
```

## 判读

- 退出正常、能看到命令自身的用法/版本，说明**注册与依赖这一层通了**。
- 产物形态：`{"ok": true, "errors": [], "stages": [...]}`
- 需要人工或外部条件（点 SNAP、真机、视觉模型 key）的步骤，标注为「未能自动验证」，不写成功。

## 复现

```bash
.venv/Scripts/python.exe -m pytest labs/ch46-toolchain -q
```
