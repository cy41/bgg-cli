"""公开资料走无窗口 WebKit。登录检查和授权附件只由 Chrome 扩展处理。"""

import fcntl
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import keepalive, native
from .i18n import tr

SITE = "https://boardgamegeek.com"


def home():
    return Path(os.environ.get("BGG_HOME") or "~/.local/share/bgg-cli").expanduser().resolve()


def positive(value):
    if not re.fullmatch(r"[0-9]{1,10}", str(value)) or int(value) < 1:
        raise ValueError(tr("Enter a positive integer ID.", "需要正整数编号。"))
    return int(value)


def reference(value, kind):
    """按命令区分游戏、文件页两套编号，保留合法的标题部分。"""
    prefix = "filepage" if kind == "file" else "boardgame"
    if str(value).isascii() and str(value).isdigit():
        number = positive(value)
        return number, f"{SITE}/{prefix}/{number}"
    url = urlsplit(value)
    pattern = "filepage" if kind == "file" else "boardgame(?:expansion)?"
    match = re.fullmatch(rf"/({pattern})/([0-9]+)(/[A-Za-z0-9_%-]+)?/?", url.path)
    if (
        url.scheme != "https"
        or url.netloc not in ("boardgamegeek.com", "www.boardgamegeek.com")
        or not match
    ):
        label = "file page" if kind == "file" else "game"
        raise ValueError(
            tr(
                f"Enter a BGG {label} ID or a URL such as https://boardgamegeek.com/{prefix}/…",
                f"请输入 BGG {prefix} 编号或 https://boardgamegeek.com/{prefix}/… 链接。",
            )
        )
    return positive(match[2]), SITE + url.path


_ROOT = Path(__file__).resolve().parents[1]
EXTENSION = (
    _ROOT.parent / "assets/chrome"
    if _ROOT.name == "scripts" and (_ROOT.parent / "SKILL.md").is_file()
    else _ROOT / "chrome"
)
RELOAD_EXTENSION = "请在 chrome://extensions 中重新加载一次已安装的「BGG 桌游资料库」扩展。"
_MESSAGES = {
    "SIGN_IN": (
        "Your BGG session expired. Sign in through Chrome and try again.",
        "BGG 登录已失效。请在 Chrome 里登录后再试。",
    ),
    "VERIFY": (
        "Could not confirm the BGG response. Check Chrome for a verification prompt.",
        "BGG 未返回可确认的结果，可能需要人工验证。请在 Chrome 中核对站点提示。",
    ),
    "NETWORK": (
        "Chrome could not fetch the attachment in the background. Check your network.",
        "Chrome 后台获取附件失败，请检查网络连接。",
    ),
    "ACCOUNT_NETWORK": (
        "Could not check your BGG session. Check your network and try again.",
        "BGG 登录检查失败，请检查网络连接后再试。",
    ),
    "CATALOG_NETWORK": (
        "Could not retrieve the public BGG file list. Check your network and try again.",
        "BGG 公开文件清单请求失败，请检查网络连接后再试。",
    ),
    "LINK_NETWORK": (
        "Could not get a download link from BGG. Try again later.",
        "从 BGG 获取授权下载地址失败，请稍后再试。",
    ),
    "TRANSFER_NETWORK": (
        "The download link was issued but the transfer failed. Check your network and try again.",
        "已取得授权下载地址，但附件传输失败，请检查网络连接后再试。",
    ),
    "NO_WINDOW": (
        "Open a regular Chrome window and try again.",
        "请打开一个 Chrome 普通窗口后重试。",
    ),
    "TAB_TAKEN": (
        "The temporary tab was selected, moved, or repurposed. The download stopped and the tab was left open.",
        "临时标签已被选中、移动或改作他用，已停止下载并保留该页。",
    ),
    "TAB_CLOSED": ("The temporary tab closed. The download stopped.", "临时标签已关闭，下载中止。"),
    "TAB_TIMEOUT": (
        "The BGG file page timed out before providing an attachment link.",
        "BGG 文件页加载超时，未取得附件链接。",
    ),
    "TAB_CLEANUP": (
        "Could not confirm that the temporary tab closed. The attachment was not archived.",
        "无法确认临时标签已自动关闭，未完成归档。",
    ),
    "CATALOG_DENIED": ("BGG denied access to the file list.", "BGG 拒绝查询文件清单。"),
    "LINK_VERIFY": (
        "BGG requires verification before issuing a download link. Open the file page in Chrome to verify.",
        "BGG 在领取附件链接时要求验证，请在 Chrome 中访问目标文件页完成验证。",
    ),
    "LINK_DENIED": (
        "BGG refused to issue a download link (HTTP 403). No attachment was received.",
        "BGG 授权服务拒绝签发附件链接（HTTP 403），未收到附件。",
    ),
    "TRANSFER_VERIFY": (
        "BGG requires verification during the transfer. Open the file page in Chrome to verify.",
        "BGG 在附件传输时要求验证，请在 Chrome 中访问目标文件页完成验证。",
    ),
    "TRANSFER_DENIED": ("BGG denied the download request.", "BGG 下载入口拒绝了本次请求。"),
    "STORAGE_DENIED": (
        "The storage service denied the download. The temporary link may have expired.",
        "附件存储服务拒绝了本次下载，临时链接可能已失效。",
    ),
    "DOWNLOAD_LIMIT": (
        "The BGG account has hit a download quota or rate limit. Try again later.",
        "BGG 账号下载额度或频率受限，请稍后再试。",
    ),
    "NO_ACCESS": ("BGG did not authorize this request.", "BGG 未授权本次请求。"),
    "NO_FILE": (
        "The attachment is no longer available. Run bgg file to check the file page.",
        "目标附件已不可用，请用 bgg file 重新核对。",
    ),
    "MISMATCH": (
        "Stopped because the game, version, attachment name, or download URL did not match.",
        "游戏、版本、附件名称或下载地址与目标不符，已停止。",
    ),
    "UNSUPPORTED": (
        "BGG did not provide a background download link or the attachment exceeds 128 MiB.",
        "BGG 未提供可用的后台下载入口，或附件超出 128 MiB。",
    ),
    "ERROR": ("The Chrome extension could not complete the request.", "Chrome 扩展未能完成请求。"),
}


def reload_extension_hint():
    return tr("Reload the BGG extension at chrome://extensions.", RELOAD_EXTENSION)


def _error_message(code):
    if code in native.LEGACY_ERRORS:
        return reload_extension_hint()
    return tr(*_MESSAGES.get(code, _MESSAGES["ERROR"]))


def _unavailable_message():
    return tr(
        f"The BGG extension is disconnected. Enable {EXTENSION} in the Chrome profile signed in to BGG.",
        f"Chrome 扩展未连接，请在已登录 BGG 的 Chrome 中启用 {EXTENSION}。",
    )


def supports_background(status):
    return keepalive.background_version(status) >= (1, 4, 0)


def require_background(status):
    session = status.get("session")
    if session == "disconnected":
        raise ValueError(
            tr("The CLI is disconnected. Run bgg login first.", "CLI 已断开，请先运行 bgg login。")
        )
    if session == "unavailable":
        raise ValueError(_unavailable_message())
    if not supports_background(status):
        raise ValueError(reload_extension_hint())
    if session == "guest":
        raise ValueError(_error_message("SIGN_IN"))
    if session == "verification_required":
        raise ValueError(_error_message("VERIFY"))
    if session != "signed_in":
        raise ValueError(tr("Could not verify the BGG session.", "无法确认 BGG 登录状态。"))


class ActionRequired(ValueError):
    """保留原有错误文本和退出码，供自动化按字段判断下一步。"""

    def __init__(self, action, hint, **details):
        super().__init__(hint)
        self.details = dict(details, next_action=action, hint=hint)


def _chrome(payload, target=None):
    try:
        response = native.request(payload, target)
        # TAB_TIMEOUT 仅表示文件页尚未给出链接且临时页已清理。只重试一次，
        # 不重试已开始的传输、限流、拒绝、人工验证、接管或清理失败。
        if target is not None and response == {"error": "TAB_TIMEOUT"} and not target.exists():
            response = native.request(payload, target)
    except native.Disconnected:
        if payload["action"] == "status":
            return {"session": "unavailable", "extension": str(EXTENSION)}
        raise ValueError(_unavailable_message()) from None
    if "error" in response:
        code = response["error"]
        if code == "SIGN_IN" and target is not None:
            # 旧扩展无法区分存储服务的 401 与 BGG 登录过期。只复查账号，不重放传输。
            current = chrome_status()
            if current["session"] == "verification_required":
                code = "VERIFY"
            elif current["session"] != "guest" or not supports_background(current):
                require_background(current)
                raise ValueError(
                    tr(
                        "Chrome is signed in, but the attachment was not authorized. Check file access.",
                        "Chrome 中已登录 BGG，但附件未获授权。请核对文件访问权限。",
                    )
                )
        hint = _error_message(code)
        action = {
            "SIGN_IN": "sign_in",
            "VERIFY": "verify",
            "LINK_VERIFY": "verify",
            "TRANSFER_VERIFY": "verify",
            "NO_WINDOW": "open_window",
        }.get(code)
        if action:
            raise ActionRequired(action, hint)
        raise ValueError(hint)
    return response


def chrome_status(*, recover=True):
    status = _chrome({"action": "status"})
    if recover and keepalive.needs_recheck(status):
        return _chrome({"action": "status"})
    return status


def _download(info, index, game, target, connect=chrome_status):
    if game and game != info["game_id"]:
        raise ValueError(
            tr(
                "The game on the file page does not match --game. No file was downloaded.",
                "文件页关联的游戏与 --game 不符，未下载。",
            )
        )
    items = info["attachments"]
    if not index and len(items) > 1:
        raise ValueError(
            tr(
                "This page has multiple versions. Check them with bgg file and select one with --index.",
                "此页有多个版本。请用 bgg file 核对后加 --index 序号。",
            )
        )
    if not 1 <= (index or 1) <= len(items):
        raise ValueError(tr("The attachment index is out of range.", "附件序号超出范围。"))
    item = items[(index or 1) - 1]
    file_id, _ = reference(info["url"], "file")
    # 只让支持临时后台标签的扩展执行联网下载。
    status = connect()
    if "next_action" in status:
        details = {k: status[k] for k in ("session", "extension") if k in status}
        raise ActionRequired(status["next_action"], status["hint"], **details)
    require_background(status)
    response = _chrome(
        dict(
            action="get", file_id=file_id, game=info["game_id"], index=index or 1, filename=item["name"]
        ),
        target,
    )
    if (
        not response.get("done")
        or not target.is_file()
        or target.stat().st_size != response.get("bytes")
    ):
        raise ValueError(
            tr("The attachment is incomplete and was not archived.", "附件内容不完整，未归档。")
        )
    return dict(info, attachment=item, path=str(target))


def _run(action, url, base, **options):
    from .public import Reader

    disconnected = base / ".disconnected"
    if action == "logout":
        disconnected.touch()
        return {"session": "disconnected", "via": "local"}
    if action == "login":
        disconnected.unlink(missing_ok=True)
    if disconnected.exists():
        if action == "status":
            return {"session": "disconnected", "via": "local"}
        raise ActionRequired(
            "reconnect",
            tr(
                "The CLI is disconnected. Run bgg login to reconnect.",
                "CLI 已断开，运行 bgg login 可重连。",
            ),
        )
    if action in ("login", "status"):
        connect = options.get("connect", chrome_status)
        return dict(connect(), via="chrome-extension")
    if action not in ("search", "game", "components", "files", "file", "get"):
        raise ValueError(tr("Unknown web operation.", "未知网页操作。"))
    game = reference(url, "game")[0] if action in ("game", "components") else None

    def read(reader):
        return reader.read("file" if action == "get" else action, url, game)

    if "reader" in options:
        result = read(options.pop("reader"))
    else:
        with Reader() as reader:
            result = read(reader)
    if action == "get":
        if reference(result["url"], "file")[0] != reference(url, "file")[0]:
            raise ValueError(
                tr("BGG returned a different file page ID.", "BGG 返回的文件页编号不一致。")
            )
        return _download(result, **options)
    if action == "file":
        result["via"] = "webkit"
    return result


def browser(action, url=SITE + "/", **kwargs):
    base = home()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (base / ".browser.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                tr(
                    "Another bgg web command is running. Wait for it to finish.",
                    "另一个 bgg 网页命令正在运行，请等它结束。",
                )
            ) from None
        return _run(action, url, base, **kwargs)
