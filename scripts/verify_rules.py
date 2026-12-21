#!/usr/bin/env python3
"""实测指定版本的 BGG 附件。拒绝把原有缓存或出版商另一版当成新下载。"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = (HERE if (HERE / "bggcli").is_dir() else HERE.parent) / "bgg"
EXPECTED = "bd8876eaa18cd8d2ad3c8935d3db11d565fae2fdc24c865d90cfb99cafcf97c4"
GET = ["get", "155409", "--game", "182874"]


def run(*args):
    result = subprocess.run([CLI, *args, "--json"], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(json.loads(result.stderr)["error"])
    return json.loads(result.stdout)


def verify():
    fresh = run(*GET, "--refresh")
    if fresh.get("via") != "chrome-extension" or fresh.get("cached") is not False:
        raise ValueError("没有通过 Chrome 实际下载。")
    path = Path(fresh["path"])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not any(s.get("type") == "bgg" and s.get("file_id") == 155409 for s in fresh["sources"]):
        raise ValueError("来源不符。")
    if (
        fresh["game_id"] != 182874
        or fresh["name"] != "mfg3511_rules_v2_0.pdf"
        or path.stat().st_size != 1380744
        or fresh["sha256"] != digest
        or digest != EXPECTED
    ):
        raise ValueError(f"下载内容与 2017 年版不同，请核对版本。实际 SHA-256 为 {digest}")
    cached = run(*GET)
    if cached.get("via") != "cache" or cached.get("cached") is not True or cached["sha256"] != digest:
        raise ValueError("复查未命中相同缓存。")
    result = run("find", "182874", "Guest cards", "--source", digest)
    if not any(h["page"] == 2 and "56 Guest cards" in h["snippet"] for h in result["hits"]):
        raise ValueError("规则书第 2 页内容未能复核。")
    return dict(
        network=True,
        cache_checked=True,
        sha256=digest,
        size=path.stat().st_size,
        path=str(path),
        game_id=182874,
        file_id=155409,
        page=2,
    )


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
