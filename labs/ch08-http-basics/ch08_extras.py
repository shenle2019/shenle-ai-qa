"""第 8 章补充实验：契约七要素的七次破坏。

同一个接口（labs/_shared/mini_api.py 起在本地），每次只改错一层：
路径 → 方法 → 头 → 鉴权 → 请求体/参数 → 期望状态码 → 期望返回结构。
每层都打印服务端真实响应，最后给出「契约对不上时先看哪一层」的排查阶梯。

纯标准库，不依赖 requests、不访问外网，跑完自动关服务：

    .venv\\Scripts\\python.exe labs\\ch08-http-basics\\ch08_extras.py

设计原则：**先破一层，再看响应**。一次改两个地方，就分不清是哪个错导致的。
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))

from mini_api import TOKENS, serve  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")


# ---------------------------------------------------------------- HTTP 小工具


def call(
    base: str,
    method: str,
    path: str,
    *,
    body: object | None = None,
    raw: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, str, dict[str, str], str]:
    """发一个请求，4xx/5xx 也当正常结果返回（不抛异常）。

    返回 (状态码, 原因短语, 响应头, 响应体文本)。
    """
    hdrs = dict(headers or {})
    data: bytes | None = None
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, resp.reason, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except HTTPError as exc:
        return exc.code, exc.reason, dict(exc.headers), exc.read().decode("utf-8", "replace")


def show(
    title: str,
    result: tuple[int, str, dict[str, str], str],
    hint: str,
    *,
    limit: int = 200,
) -> None:
    status, reason, headers, text = result
    body = text if len(text) <= limit else text[:limit] + "..."
    print(f"\n## {title}")
    print(f"  {status} {reason}")
    if "Location" in headers:
        print(f"  Location: {headers['Location']}")
    if "Content-Type" in headers:
        print(f"  Content-Type: {headers['Content-Type']}")
    print(f"  body: {body or '(empty)'}")
    print(f"  -> {hint}")


def login(base: str, username: str = "alice", password: str = "secret") -> str:
    status, _, _, text = call(base, "POST", "/api/login", body={"username": username, "password": password})
    assert status == 200, f"登录失败：{status} {text}"
    return json.loads(text)["token"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def multipart(field: str, filename: str, payload: bytes, boundary: str | None = None) -> tuple[bytes, str]:
    """手搓一个最小 multipart 报文：一个文件字段，没有其他字段。"""
    boundary = boundary or "----ch08" + uuid.uuid4().hex[:8]
    edge = boundary.encode()
    body = b"".join(
        [
            b"--" + edge + b"\r\n",
            f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: text/plain\r\n\r\n",
            payload + b"\r\n",
            b"--" + edge + b"--\r\n",
        ]
    )
    return body, f"multipart/form-data; boundary={boundary}"


def main() -> None:
    with serve() as base:
        print(f"SUT: {base}（labs/_shared/mini_api.py，进程内起）")
        token = login(base)
        auth = bearer(token)

        # 0. 先留一条「全对」的基线，后面每层都跟它比
        base_ok = call(base, "POST", "/api/users", body={"name": "dave", "role": "tester"})
        show("基线：全部按契约来", base_ok, "201 + Location + 与请求一致的 body，这一条是后面所有对比的参照")
        print(f"  创建成功，服务端 id={json.loads(base_ok[3])['id']}")

        # ---------------- 第 1 层：路径 ----------------
        show(
            "【破坏 1/7｜路径】POST /api/user（少一个 s）",
            call(base, "POST", "/api/user", body={"name": "erin"}),
            "404 + error=not_found，body 里还带回了服务端解析出的 path：路由根本没匹配上",
        )
        show(
            "【破坏 1b｜路径参数】GET /api/users/abc（id 不是数字）",
            call(base, "GET", "/api/users/abc", headers=auth),
            "404：路径形状对了，但这一段不是合法 id，被当成不存在的资源",
        )

        # ---------------- 第 2 层：方法 ----------------
        show(
            "【破坏 2/7｜方法】PUT /api/orders（订单不支持整体替换）",
            call(base, "PUT", "/api/orders", body={"items": []}, headers=auth),
            "405 + error=method_not_allowed：路径存在、方法不在允许集里，这是 405 与 404 的分界",
        )
        show(
            "【破坏 2b｜方法】DELETE /api/users（对集合做删除）",
            call(base, "DELETE", "/api/users", headers=auth),
            "404：服务端只认 /api/users/<id>，集合级 DELETE 没有路由，不是 405",
        )

        # ---------------- 第 3 层：头 ----------------
        show(
            "【破坏 3/7｜头】用表单的 Content-Type 发一段合法 JSON",
            call(
                base,
                "POST",
                "/api/users",
                raw=b'{"name":"frank"}',
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ),
            "201：居然成功了——服务端根本没校验 Content-Type，只要 body 能 json.loads 就放行；"
            "契约写的是 application/json，实现少了一道检查，这是缺陷，靠「故意发错头」的用例才抓得到",
        )
        show(
            "【破坏 3b｜头与体错位】Content-Type: application/json，实际发的是 a=1&b=2",
            call(
                base,
                "POST",
                "/api/users",
                raw=b"name=gina&role=tester",
                headers={"Content-Type": "application/json"},
            ),
            "422：这是「头对了、体不对」，比上一条更像真实事故——前端切了表单序列化，头没跟着改",
        )
        show(
            "【破坏 3c｜上传的 Content-Type】POST /api/upload 用 JSON 发文件元信息",
            call(base, "POST", "/api/upload", body={"file": "note.txt"}),
            "415 Unsupported Media Type：上传接口只收 multipart/form-data，这一层在解析 body 之前就拦下了",
        )

        # ---------------- 第 4 层：鉴权 ----------------
        show(
            "【破坏 4/7｜鉴权·没带】GET /api/users 不带 Authorization",
            call(base, "GET", "/api/users"),
            "401：先看有没有 Authorization 头，再看 Bearer 前缀",
        )
        show(
            "【破坏 4b｜鉴权·乱写】Authorization: Bearer not-a-real-token",
            call(base, "GET", "/api/users", headers={"Authorization": "Bearer not-a-real-token"}),
            "401：头在、格式对、值服务端不认识；和「没带」返回同一个码，但日志里要能区分",
        )
        show(
            "【破坏 4c｜鉴权·前缀错】Authorization: not-a-real-token（漏了 Bearer）",
            call(base, "GET", "/api/users", headers={"Authorization": "not-a-real-token"}),
            "401：mini_api 只认 startswith('Bearer ')，少个前缀等于没带",
        )

        # 过期 token：登录后把服务端内存里的到期时间改到过去，模拟「token 到期」
        expired = login(base)
        TOKENS[expired]["expires_at"] = time.time() - 1
        show(
            "【破坏 4d｜鉴权·过期】token 有效期内改成已过期",
            call(base, "GET", "/api/users", headers=bearer(expired)),
            "401：与「没带」「乱写」同码不同因，用例要分开写，否则实现只判其中一种时测不出来",
        )

        # ---------------- 第 5 层：体与参数 ----------------
        show(
            "【破坏 5/7｜参数位置】name 放进 query，body 里没有",
            call(base, "POST", "/api/users?name=henry", body={"role": "tester"}),
            "422 + message=name 必填：query 里的 name 服务端不读，参数放错位置等于没传",
        )
        show(
            "【破坏 5b｜参数约束】GET /api/users?size=101（超过上限 100）",
            call(base, "GET", "/api/users?size=101", headers=auth),
            "422 + message 里写明 page>=1 且 1<=size<=100：范围校验属于业务校验，不是 400",
        )
        show(
            "【破坏 5c｜参数类型】下单 qty=\"abc\"",
            call(base, "POST", "/api/orders", body={"items": [{"sku": "A-1", "qty": "abc"}]}, headers=auth),
            "422，但 message 是 Python 的 int() 报错原文：错误信息泄漏了实现细节，这是缺陷",
        )
        show(
            "【破坏 5d｜必填缺失】下单 items=[]",
            call(base, "POST", "/api/orders", body={"items": []}, headers=auth),
            "422 + items 不能为空：空集合和缺字段都是 422，但提示要能指到字段",
        )

        # ---------------- 第 6 层：状态码 ----------------
        created = call(base, "POST", "/api/users", body={"name": "ivan"})
        status, reason, headers, text = created
        print("\n## 【破坏 6/7｜状态码】创建接口返回 201，客户端却断言 200")
        print(f"  实际: {status} {reason}，Location={headers.get('Location')}")
        try:
            assert status == 200, f"期望 200，实际 {status}"
        except AssertionError as exc:
            print(f"  断言: {exc}")
        print("  -> 不是接口错，是断言写错层：创建资源按约定就是 201，改断言，别改服务端")

        replay = call(base, "POST", "/api/users", body={"name": "ivan"})
        show(
            "【破坏 6b｜状态码】同名再建一次",
            replay,
            "409 + duplicate_name：和 422 的区别是「与现有状态冲突」，不是「这条数据本身不合法」",
        )
        del_resp = call(base, "DELETE", f"/api/users/{json.loads(text)['id']}", headers=auth)
        print("\n## 【破坏 6c｜状态码】DELETE 成功")
        print(f"  {del_resp[0]} {del_resp[1]}，body 长度={len(del_resp[3])}")
        print("  -> 204 按约定不能有 body，客户端解析 JSON 会直接炸；别对 204 调 .json()")

        # ---------------- 第 7 层：返回结构 ----------------
        page = call(base, "GET", "/api/users?page=1&size=2", headers=auth)
        payload = json.loads(page[3])
        print("\n## 【破坏 7/7｜返回结构】以为外面包了一层 data")
        print(f"  顶层字段: {sorted(payload)}")
        try:
            payload["data"]["items"]
        except KeyError as exc:
            print(f"  KeyError: {exc}")
        print("  -> 契约里没写包裹层，客户端却按包裹层取值；先对齐结构，再谈字段类型")

        first = payload["items"][0]
        print(f"\n  单条记录字段: {sorted(first)}")
        print(f"  created_at = {first['created_at']!r}（naive，没有时区偏移）")
        print("  -> 同一条记录，字段名/字段类型/时间格式都是契约的一部分，缺一项都算结构不完整")

        # ---------------- 收尾：幂等与 multipart 的正确形状 ----------------
        print("\n## 补测 A：幂等键——同一个 key 发两次")
        key_headers = {**auth, "Idempotency-Key": "ch08-demo-001"}
        payload_items = {"items": [{"sku": "A-1", "qty": 2}]}
        first_order = call(base, "POST", "/api/orders", body=payload_items, headers=key_headers)
        second_order = call(base, "POST", "/api/orders", body=payload_items, headers=key_headers)
        oid1, oid2 = json.loads(first_order[3])["id"], json.loads(second_order[3])["id"]
        print(f"  第一次: {first_order[0]} id={oid1}")
        print(f"  第二次: {second_order[0]} id={oid2}")
        print(f"  同一个订单: {oid1 == oid2}")
        print("  -> 201 是「这次真的创建了」，200 是「重放上一次的结果」，两者都符合契约")

        print("\n## 补测 B：幂等键——换一个 key")
        other_key = {**auth, "Idempotency-Key": "ch08-demo-002"}
        other_order = call(base, "POST", "/api/orders", body=payload_items, headers=other_key)
        print(f"  状态 {other_order[0]}，id={json.loads(other_order[3])['id']}（新订单，说明幂等的作用域是 key）")

        print("\n## 补测 B2：同一个 key、换一个 body")
        changed = call(
            base,
            "POST",
            "/api/orders",
            body={"items": [{"sku": "B-9", "qty": 9}]},
            headers={**auth, "Idempotency-Key": "ch08-demo-001"},
        )
        changed_body = json.loads(changed[3])
        print(f"  状态 {changed[0]}，id={changed_body['id']}，items={changed_body['items']}")
        print("  -> 200 但返回的是上一单：实现只按 key 查表，没比对 body 指纹。")
        print("     客户端以为下了新单，其实什么都没发生——这类缺陷只能靠「同 key 换 body」的用例抓")

        print("\n## 补测 C：multipart 上传的正确报文")
        raw_body, content_type = multipart("file", "note.txt", b"hello sut")
        print(f"  Content-Type: {content_type}")
        print("  报文前 200 字节（\\r\\n 显示为字面量）:")
        head = raw_body[:200].decode("latin-1").replace("\r\n", "\\r\\n")
        print(f"    {head}")
        up = call(base, "POST", "/api/upload", raw=raw_body, headers={"Content-Type": content_type})
        show("上传结果", up, "201 + name/size：边界串必须和 Content-Type 里的 boundary 完全一致")
        show(
            "下载回来 /api/files/note.txt",
            call(base, "GET", "/api/files/note.txt"),
            "200 + Content-Disposition，body 是原始字节：二进制接口不要用 .json() 解析",
        )
        missing = multipart("other", "x.txt", b"x")
        show(
            "multipart 里字段名写错（other 而不是 file）",
            call(base, "POST", "/api/upload", raw=missing[0], headers={"Content-Type": missing[1]}),
            "422 + 缺少 file 字段：报文合法、字段名不对，这一层只能靠文档或抓包发现",
        )

        # ---------------- 排查阶梯 ----------------
        print("\n---- 契约对不上时，先看哪一层 ----")
        ladder = [
            ("404", "路径层", "路由没匹配：先对 URL、复数、路径参数格式"),
            ("405", "方法层", "路径对、方法不在允许集：对文档里的 methods"),
            ("415", "头/媒体类型层", "Content-Type 不被接受：上传要 multipart，JSON 要 application/json"),
            ("401", "鉴权层", "没带 / 前缀错 / 值不认识 / 过期，四种分开记日志"),
            ("422", "体与参数层", "字段缺失、类型错、范围越界、参数放错位置"),
            ("409", "状态层", "和现有资源冲突：重名、已支付、已删除"),
            ("201/200/204", "状态码层", "先确认契约要哪个，再改断言；204 不许有 body"),
            ("200 但结构不对", "返回结构层", "包裹层、字段名、字段类型、时间格式、空值约定"),
        ]
        for code, layer, action in ladder:
            print(f"  {code:<14} {layer:<12} {action}")
        print("\n一句话：**从外往里查**。协议层（路径/方法/头/鉴权）没通，别去猜业务字段。")


if __name__ == "__main__":
    main()
