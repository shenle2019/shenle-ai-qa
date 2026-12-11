## 8.5 本章实操

本章的实验全在 `labs/ch07-testkit/`，21 条测试对应三块能力：

| 文件 | 覆盖什么 | 对应正文 |
| --- | --- | --- |
| `labs/ch07-testkit/testkit/data.py` | 校验器（类型/边界/必填）、数据生成（可复现 seed） | §3 §4 |
| `labs/ch07-testkit/testkit/io.py` | JSON / CSV 落盘与唯一文件名 | §5 |
| `labs/ch07-testkit/demo.py` | 把三块串起来跑一遍并打印结果 | §6 §7 |
| `labs/ch07-testkit/conftest.py` | 落盘夹具（自动清理 `_out/`） | §6 |

跑法：

```powershell
# 直接看输出（不需要 pytest）
.\.venv\Scripts\python.exe labs\ch07-testkit\demo.py

# 跑测试
.\.venv\Scripts\python.exe -m pytest labs\ch07-testkit -q
```

实测（2026-12-11）：`demo.py` 打印校验通过/失败各一条、`orders-<时间戳>.json` 的落盘路径、CSV 前两行；`pytest labs\ch07-testkit -q` 输出 `21 passed`。

