#!/usr/bin/env python3
"""同一本机桥接会话依次下载《奥地利大饭店》规则和卡表，逐份复核缓存。"""

import json
import sys
from pathlib import Path

if not __package__:
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here.parent))
    if (here / "bggcli").is_dir():
        sys.path.insert(0, str(here))

from bggcli import library, native, web  # noqa: E402
from scripts import verify_rules  # noqa: E402

GAME = 182874
FILES = (
    (155409, 1380744, verify_rules.EXPECTED),
    (223537, 60593, "e182a2349efd6c825b1ee77b0ac5aa0163c5970ab507ca9bcc6432b9404e94c3"),
)


def bridge():
    # 每条 Chrome 原生消息长连接由一个独立进程监听。进程重连时会重建套接字。
    try:
        stat = native._socket_info(native._path())
    except FileNotFoundError:
        raise ValueError("Chrome 扩展未连接。") from None
    return stat.st_dev, stat.st_ino, getattr(stat, "st_birthtime", None)


def check(item, file_id, size, digest, cached):
    via = "cache" if cached else "chrome-extension"
    if item.get("via") != via or item.get("cached") is not cached:
        raise ValueError("复查未命中本地缓存。" if cached else "未通过 Chrome 实际下载。")
    if item["game_id"] != GAME or not any(
        src.get("type") == "bgg"
        and src.get("file_id") == file_id
        and src.get("index") == 1
        and web.reference(src["url"], "file")[0] == file_id
        for src in item["sources"]
    ):
        raise ValueError("游戏或附件来源不符。")
    path = Path(item["path"])
    if item["size"] != size or path.stat().st_size != size:
        raise ValueError("字节数与指定版本不符。")
    if item["sha256"] != digest or library.checksum(path) != digest:
        raise ValueError("SHA-256 与指定版本不符。")
    return path


def verify():
    connection = bridge()
    status = web.browser("status")
    web.require_background(status)
    if bridge() != connection:
        raise ValueError("检查登录状态时 Chrome 桥接已重连，请重新验证。")
    verified = []
    for file_id, size, digest in FILES:
        args = ("get", str(file_id), "--game", str(GAME))
        try:
            fresh = verify_rules.run(*args, "--refresh")
            if bridge() != connection:
                raise ValueError("Chrome 桥接已重连，无法证明两次下载使用同一连接。")
            path = check(fresh, file_id, size, digest, False)
            cached = verify_rules.run(*args)
            if check(cached, file_id, size, digest, True) != path:
                raise ValueError("复查命中了不同的归档。")
            if bridge() != connection:
                raise ValueError("缓存复查期间 Chrome 桥接已重连。")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"文件页 {file_id} · {exc}") from None
        verified.append(
            dict(file_id=file_id, size=size, sha256=digest, network=True, cache_checked=True)
        )
    return dict(
        ok=True,
        game_id=GAME,
        mode=status["mode"],
        extension_version=status["extension_version"],
        same_bridge=True,
        files=verified,
    )


def main():
    try:
        print(json.dumps(verify(), ensure_ascii=False))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
