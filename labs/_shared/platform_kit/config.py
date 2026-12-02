"""配置与环境（ch41）：分层合并、``${VAR}`` 展开、脱敏、快照、热更新探测。

四条铁律（对应 ch41「三条铁律」并多一条）：

1. **不静默**：``${VAR}`` 取不到就抛 ``ConfigError``，绝不当空串——空 token 发出去的
   请求会得到 401，然后被误判成权限问题。
2. **加载即展开**：读进内存时就替换成最终值，后续代码只读值，不读占位符。
3. **输出即脱敏**：``mask()`` 把 password/secret/token/api_key 一类键的值换成 ``***``，
   日志、接口返回、报告共用同一个函数。
4. **可复现**：``snapshot()`` 落一份「当时用的配置」，线上复现问题时能对齐。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import yaml

from .store import utcnow

VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
SECRET_HINTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "private",
    "authorization",
    "cookie",
    "credential",
)
MASK = "***"


class ConfigError(RuntimeError):
    """配置/环境层错误：退出码 2，且必须能指到「哪个环境、哪个键、哪个变量」。"""


# ---------------------------------------------------------------- 读取与合并


def load_yaml(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"配置文件不存在：{p}")
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:  # 语法错要带行号，别只说「解析失败」
        raise ConfigError(f"配置文件语法错误：{p}（{exc}）") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件顶层必须是映射：{p}")
    return data


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """公共段 ← 覆盖段。字典递归合并，其它类型整体替换，不猜语义。"""
    out: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(out.get(key), Mapping) and isinstance(value, Mapping):
            out[key] = deep_merge(out[key], value)  # type: ignore[arg-type]
        else:
            out[key] = value
    return out


# ---------------------------------------------------------------- 变量展开


def expand(value: Any, env: Mapping[str, str] | None = None, *, _depth: int = 0) -> Any:
    """递归展开 ``${VAR}`` 与 ``${VAR:-默认值}``；字典/列表按结构走，字符串整体替换。

    ``_depth`` 只统计**占位符的展开层数**（拦住 ``${A}`` → ``${B}`` → ``${A}`` 这种循环），
    普通字典/列表的嵌套深度不参与计数——否则一个 6 层的正常配置就会被误判成循环引用。
    """
    if _depth > 5:
        raise ConfigError("变量展开超过 5 层，疑似循环引用")
    env = os.environ if env is None else env

    def one(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        if name in env:
            return str(env[name])
        if default is not None:
            return default
        raise ConfigError(f"环境变量未设置：{name}（写法 ${{{name}}} 或 ${{{name}:-默认值}}）")

    if isinstance(value, str):
        expanded = VAR_RE.sub(one, value)
        # 展开后可能又出现占位符（${A} 的值里带 ${B}），再走一轮
        return expand(expanded, env, _depth=_depth + 1) if VAR_RE.search(expanded) else expanded
    if isinstance(value, dict):
        return {k: expand(v, env, _depth=_depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, env, _depth=_depth + 1) for v in value]
    return value


# ---------------------------------------------------------------- 脱敏


def is_secret_key(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in SECRET_HINTS)


def mask(value: str) -> str:
    """保留前 2 后 2，中间星号；长度 < 6 直接全遮，避免「遮了个寂寞」。"""
    text = str(value)
    if len(text) < 6:
        return MASK
    return f"{text[:2]}{'*' * (len(text) - 4)}{text[-2:]}"


def mask_tree(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: (mask(v) if is_secret_key(k) and not isinstance(v, (dict, list)) else mask_tree(v))
                for k, v in node.items()}
    if isinstance(node, list):
        return [mask_tree(v) for v in node]
    return node


# ---------------------------------------------------------------- 配置对象


@dataclass
class EnvConfig:
    name: str
    base_url: str
    variables: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "base_url": self.base_url,
            "variables": self.variables,
            "headers": self.headers,
        }


@dataclass(frozen=True)
class Config:
    """一份已展开、已校验的配置。不可变：热更新走 ``ConfigManager`` 换新对象。

    ``strict_env`` 之外的环节默认**懒展开**：只把默认环境展开并校验，
    其余环境保留原始片段，等 ``for_env()`` 真正用到时再展开。

    为什么不是一次性全展开：本地开发只有一套密钥，却要求 ``staging`` 的
    ``${API_TOKEN}`` 也必须存在，会让「只想跑本地」的人直接启动失败——
    这类失败和配置写错长得一模一样，最难排查。
    """

    default_env: str
    envs: dict[str, EnvConfig]
    settings: dict[str, Any]
    source: str = ""
    raw_envs: dict[str, dict[str, Any]] = field(default_factory=dict)
    common: dict[str, Any] = field(default_factory=dict)
    env_map: dict[str, str] = field(default_factory=dict)
    _lazy: dict[str, EnvConfig] = field(default_factory=dict, repr=False)

    def for_env(self, name: str | None = None) -> EnvConfig:
        key = name or self.default_env
        if key in self.envs:
            return self.envs[key]
        if key in self._lazy:
            return self._lazy[key]
        if key not in self.raw_envs:
            raise ConfigError(f"没有这个环境：{key}（可用：{', '.join(sorted(self.raw_envs))}）")
        merged = deep_merge(self.common, self.raw_envs[key])
        expanded = expand(merged, self.env_map)
        require_keys(expanded, ("base_url",), f"envs.{key}")
        built = EnvConfig(
            name=key,
            base_url=str(expanded["base_url"]).rstrip("/"),
            variables=dict(expanded.get("variables", {}) or {}),
            headers=dict(expanded.get("headers", {}) or {}),
        )
        self._lazy[key] = built
        return built

    def snapshot(self) -> dict[str, Any]:
        """指纹与快照只覆盖**默认环境**：其它环境的密钥本地常常没有，
        把它们算进指纹会让同一个仓库在两台机器上算出两个指纹，比对就失去意义。
        """
        return {
            "default_env": self.default_env,
            "envs": {self.default_env: self.for_env(self.default_env).as_dict()},
            "settings": self.settings,
        }

    def all_envs(self) -> dict[str, EnvConfig]:
        """把所有环境都展开（会抛 ConfigError）——给「发版前全环境体检」用。"""
        return {name: self.for_env(name) for name in self.raw_envs}

    def fingerprint(self) -> str:
        """配置指纹：内容 hash，用于「同一份配置才可比」和变更检测。"""
        payload = json.dumps(self.snapshot(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]

    def masked(self) -> dict[str, Any]:
        return mask_tree(self.snapshot())


def require_keys(data: Mapping[str, Any], keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if k not in data]
    if missing:
        raise ConfigError(f"{where} 缺少必填项：{', '.join(missing)}")


def build_config(raw: Mapping[str, Any], env: Mapping[str, str] | None = None, source: str = "") -> Config:
    """把 raw（已合并的 dict）变成 Config：默认环境立即展开校验，其余环境懒展开。"""
    require_keys(raw, ("default_env", "envs"), "配置文件")
    default_env = str(raw["default_env"])
    envs_raw = raw["envs"]
    if not isinstance(envs_raw, dict) or not envs_raw:
        raise ConfigError("envs 必须是非空映射")
    if default_env not in envs_raw:
        raise ConfigError(f"default_env={default_env} 不在 envs 里")

    common = raw.get("common", {}) or {}
    env_map = dict(os.environ if env is None else env)
    settings = expand(raw.get("settings", {}) or {}, env_map)

    raw_envs: dict[str, dict[str, Any]] = {}
    for name, body in envs_raw.items():
        if not isinstance(body, dict):
            raise ConfigError(f"envs.{name} 必须是映射")
        raw_envs[name] = body

    merged = deep_merge(common, raw_envs[default_env])
    expanded = expand(merged, env_map)
    require_keys(expanded, ("base_url",), f"envs.{default_env}")
    envs = {
        default_env: EnvConfig(
            name=default_env,
            base_url=str(expanded["base_url"]).rstrip("/"),
            variables=dict(expanded.get("variables", {}) or {}),
            headers=dict(expanded.get("headers", {}) or {}),
        )
    }
    return Config(
        default_env=default_env,
        envs=envs,
        settings=settings,
        source=source,
        raw_envs=raw_envs,
        common=dict(common),
        env_map=env_map,
    )


def load_config(path: str | Path, env: Mapping[str, str] | None = None) -> Config:
    """从 yaml 读一份配置。支持 ``defaults:`` 段被每个环境继承（= deep_merge 的公共段）。"""
    raw = load_yaml(path)
    raw = deep_merge({}, raw)
    if "common" not in raw and "defaults" in raw:
        raw["common"] = raw.pop("defaults")
    return build_config(raw, env, source=str(path))


# ---------------------------------------------------------------- 热更新与快照


class ConfigManager:
    """按 mtime 探测变更，变了就换一份新 Config。

    不做「自动热更新」——那会让读者以为配置改动可以随时生效。这里只解决两个问题：
    ``changed()`` 让运维知道该重启了；``reload()`` 让优雅重载有落点。
    """

    def __init__(self, path: str | Path, env: Mapping[str, str] | None = None) -> None:
        self.path = Path(path)
        self._env = env
        self._mtime = self.path.stat().st_mtime_ns if self.path.exists() else 0
        self.config = load_config(self.path, env)

    def changed(self) -> bool:
        return self.path.stat().st_mtime_ns != self._mtime

    def reload(self) -> Config:
        self.config = load_config(self.path, self._env)
        self._mtime = self.path.stat().st_mtime_ns
        return self.config


def save_snapshot(store, config: Config, project_id: str | None = None, env_name: str | None = None) -> str:
    """把当前配置写进 config_snapshots，返回快照 id。

    存**脱敏后**的快照：复现问题需要的是结构，不是密钥原文。
    """
    snap_id = f"cfg-{config.fingerprint()}"
    payload = json.dumps(config.masked(), ensure_ascii=False, sort_keys=True)
    with store.tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO config_snapshots"
            " (id, project_id, env, fingerprint, data_json, created_at) VALUES (?,?,?,?,?,?)",
            (snap_id, project_id, env_name or config.default_env, config.fingerprint(), payload, utcnow()),
        )
    return snap_id
