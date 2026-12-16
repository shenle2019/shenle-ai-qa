# scenario.yaml 字段与错误对照

## 必填九项

```json
{
  "name": "mini-shop",
  "users": 10,
  "spawn_rate": 2,
  "duration_s": 10,
  "shape": "step",
  "think_time": [0.2, 0.8],
  "accounts": [{"username": "alice", "password": "pw-alice"}],
  "thresholds": {"p95_ms": 300, "error_rate": 0.05},
  "endpoints": [{"name": "products", "method": "GET", "path": "/api/products"}]
}
```

## 常见错误信息

| 错误 | 含义 | 处置 |
| --- | --- | --- |
| `缺字段: users` | 九项缺一 | 用户补值，不猜 |
| `shape 只能是 constant/step/spike` | 形状拼错或用了别的词 | 从三选一 |
| `think_time 必须是 [min, max] 且 0<=min<=max` | 区间写反 | 交换或修数 |
| `accounts 至少有 1 个` | 空数组 | 至少补一个账号 |
| `endpoint 缺 name/method/path` | 接口条目不全 | 补全后重新校验 |
| `thresholds 缺 p95_ms` | 没有门禁 | 补阈值 |

## 形状语义

- `constant`：整段固定 `users`，1 个阶段。
- `step`：4 段线性抬升，最后一段 = `users`；`users < 4` 时阶段非严格递增。
- `spike`：3 段（低 → 尖峰 → 回落），用于削峰验证。
