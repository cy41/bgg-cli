"""在 macOS 后台读取 BGG 公开页面，不挂接用户的浏览器。"""

import contextlib
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

from . import pages, web
from .i18n import tr


class Unavailable(ValueError):
    """页面验证或环境不可用时，停止整批操作。"""


class Reader:
    def __init__(self):
        self.process = None
        self.last = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        p = self.process
        if p:
            with contextlib.suppress(BrokenPipeError):
                p.stdin.close()
            try:
                p.wait(2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()

    def _view(self, url, action):
        if (web.home() / ".disconnected").exists():
            raise Unavailable(
                tr(
                    "The CLI is disconnected. Run bgg login to reconnect.",
                    "CLI 已断开，运行 bgg login 可重连。",
                )
            )
        if sys.platform != "darwin":
            raise Unavailable(
                tr(
                    "Reading public BGG pages requires WebKit on macOS.",
                    "读取 BGG 公开页面需要 macOS WebKit。",
                )
            )
        if not self.process:
            source = Path(__file__).with_suffix(".swift")
            binary = source.parents[1] / "output/bin/public"
            command = (
                [str(binary)]
                if binary.exists() and binary.stat().st_mtime_ns >= source.stat().st_mtime_ns
                else ["swift", str(source)]
            )
            self.process = subprocess.Popen(
                [*command, str(source.parent.resolve())],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                env={k: v for k, v in os.environ.items() if k != "BGG_TOKEN"},
            )
        time.sleep(max(0, self.last + 3 - time.monotonic()))
        self.last = time.monotonic()
        p = self.process
        try:
            p.stdin.write(json.dumps(dict(url=url, action=action)) + "\n")
            p.stdin.flush()
        except BrokenPipeError:
            raise Unavailable(
                tr("The background reader stopped. Try again.", "后台读取进程已停止，请重试。")
            ) from None
        if not select.select([p.stdout], [], [], 50)[0]:
            raise Unavailable(
                tr("Timed out while reading the public page.", "读取公开页面超时，已停止。")
            )
        try:
            view = json.loads(p.stdout.readline())
        except ValueError:
            raise Unavailable(
                tr(
                    "Could not read the page in the background. Check macOS WebKit and the Swift tools.",
                    "后台网页读取失败，请检查 macOS WebKit 与 Swift 工具。",
                )
            ) from None
        if "error" in view:
            message = view["error"]
            if message == "网页未能提供可核验的公开内容，已停止。":
                message = tr("The page did not return verifiable public content.", message)
            raise Unavailable(message)
        return view

    def read(self, action, url, game=None, page=1, image_id=None):
        view = self._view(url, action)
        if action == "search":
            return pages.search(view["rows"])
        if action == "files":
            return pages.files(view["rows"])
        if action == "file":
            info = pages.file(view)
            if not info:
                raise Unavailable(
                    tr(
                        "Could not verify the attachments on the BGG file page.",
                        "无法核对 BGG 文件页中的附件。",
                    )
                )
            return info
        if action in ("game", "components"):
            result = pages.game(view["rows"], game, action)
            if not result:
                raise Unavailable(tr("Could not verify the game ID.", "无法核对游戏编号。"))
            return result
        if action == "picture":
            result = pages.picture(view, game, image_id)
        elif action == "gallery":
            result = pages.gallery(view["rows"], game, page)
        else:
            result = pages.game(view["rows"], game, "images")
        if not result:
            raise Unavailable(
                tr(
                    "Could not verify the BGG image’s game, ID, dimensions, or page number.",
                    "无法核对 BGG 图片的游戏、编号、尺寸或页码。",
                )
            )
        return result
