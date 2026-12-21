"""只在主动登录或确实需要联网获取附件时准备 Chrome 连接。"""

import time

from . import setup, web
from .i18n import tr

# 扩展每 5 秒尝试重新连接本机程序。先给它一次机会，避免过早提示用户操作。
BRIDGE_GRACE = 6
INTERACTIVE_WAIT = 180


def describe(status, *, prepared=False):
    """返回下一步。状态查询不安装、不主动恢复已断开的资料库。"""
    session = status["session"]
    if session == "disconnected":
        action = "reconnect"
        hint = tr("Run bgg login to reconnect.", "运行 bgg login 重新连接。")
    elif session == "unavailable":
        if not prepared:
            action = "reconnect"
            hint = tr(
                "Run bgg login to check and repair the connection.", "运行 bgg login 检查并修复连接。"
            )
        else:
            action = "connect_extension"
            hint = (
                tr(
                    "Extension not connected. Open a regular Chrome window. At chrome://extensions, "
                    "enable the BGG extension. For first use, turn on Developer mode and choose "
                    "Load unpacked. Select this folder",
                    "扩展未连接。请打开 Chrome 普通窗口，在 chrome://extensions 启用「BGG 桌游资料库」。"
                    "首次使用请开启开发者模式，点「加载已解压的扩展程序」，选择此目录",
                )
                + "\n"
                + str(web.EXTENSION)
            )
    elif not web.supports_background(status):
        action = "reload_extension"
        hint = web.reload_extension_hint()
    elif session == "guest":
        action = "sign_in"
        hint = tr(
            "Sign in at https://boardgamegeek.com/login in the Chrome profile with the BGG extension.",
            "请在启用扩展的 Chrome 个人资料中登录 https://boardgamegeek.com/login 。",
        )
    elif session == "verification_required":
        action = "verify"
        hint = tr(
            "Complete the verification at https://boardgamegeek.com/ in Chrome.",
            "请在 Chrome 中访问 https://boardgamegeek.com/ 完成人工验证。",
        )
    else:
        return status
    return dict(status, next_action=action, hint=hint)


def connect(wait=None, notify=None):
    """只轮询登录状态。拒绝、限流、网络错误和实际传输均不重试。"""
    status = web.chrome_status(recover=wait != 0)
    registered = False
    shown = None
    started = time.monotonic()
    while True:
        if status["session"] == "unavailable" and not registered:
            try:
                setup.install("chrome")
            except (ValueError, OSError) as exc:
                raise web.ActionRequired("check_installation", str(exc)) from exc
            registered = True

        status = describe(status, prepared=True)
        action = status.get("next_action")
        if not action:
            return status

        # 非交互模式仍等待扩展自动重连，不等待人工操作。显式 --wait 0 立即返回。
        limit = wait if wait is not None else (BRIDGE_GRACE if action == "connect_extension" else 0)
        elapsed = time.monotonic() - started
        if elapsed >= limit:
            return status
        if action == "connect_extension":
            delay = 0.5 if elapsed < BRIDGE_GRACE else 2
        else:
            delay = 15 if action == "verify" else 5
        if notify and shown != action and (action != "connect_extension" or elapsed >= BRIDGE_GRACE):
            notify(status["hint"])
            shown = action
        time.sleep(min(delay, limit - elapsed))
        status = web.chrome_status(recover=action != "sign_in")
