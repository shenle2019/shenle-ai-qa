"""线上平台（Railway）核验：新技能是否已进手册并可下载。"""

import json
import os
import urllib.request
from pathlib import Path

BASE = "https://ai-qa-lab-production.up.railway.app"


def api_key() -> str:
    for candidate in [Path.home() / ".dsh" / "ai-qa-lab.key", Path("E:/ailearning/ai-qa-lab/.env")]:
        if candidate.exists():
            text = candidate.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                if line.strip().startswith("APP_API_KEY"):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get("APP_API_KEY", "")


def get(path: str):
    headers = {}
    key = api_key()
    if key:
        headers["X-API-Key"] = key
    req = urllib.request.Request(BASE + path, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, resp.read()


def main() -> None:
    status, body = get("/api/platform/skill-docs")
    data = json.loads(body)
    slugs = [d["slug"] for d in data]
    print("skill-docs:", status, "count", len(data), "has platform-kit:", "shenle-platform-kit" in slugs)
    status, body = get("/api/platform/skill-docs/shenle-platform-kit")
    print("doc:", status, "bytes", len(body))
    status, body = get("/api/platform/skill-docs/shenle-platform-kit/download")
    print("zip:", status, "magic", body[:2])


if __name__ == "__main__":
    main()
