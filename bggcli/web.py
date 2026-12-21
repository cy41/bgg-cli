"""公开资料走无窗口 WebKit。登录检查和授权附件只由 Chrome 扩展处理。"""

import fcntl
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import native

SITE = "https://boardgamegeek.com"


def home():
    return Path(os.environ.get("BGG_HOME") or "~/.local/share/bgg-cli").expanduser().resolve()


def positive(value):
    if not re.fullmatch(r"[0-9]{1,10}", str(value)) or int(value) < 1:
        raise ValueError("需要正整数编号。")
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
        raise ValueError(f"请输入 BGG {prefix} 编号或 https://boardgamegeek.com/{prefix}/… 链接。")
    return positive(match[2]), SITE + url.path


_ROOT = Path(__file__).resolve().parents[1]
EXTENSION = (
    _ROOT.parent / "assets/chrome"
    if _ROOT.name == "scripts" and (_ROOT.parent / "SKILL.md").is_file()
    else _ROOT / "chrome"
)
RELOAD_EXTENSION = "请在 chrome://extensions 中重新加载一次已安装的「BGG 桌游资料库」扩展。"
ERRORS = {
    **dict.fromkeys(native.LEGACY_ERRORS, RELOAD_EXTENSION),
    "SIGN_IN": "BGG 登录已失效。请在 Chrome 里登录后再试。",
    "VERIFY": "BGG 未返回可确认的结果，可能需要人工验证。请在 Chrome 中核对站点提示。",
    "NETWORK": "Chrome 后台获取附件失败，请检查网络连接。",
    "ACCOUNT_NETWORK": "BGG 登录检查失败，请检查网络连接后再试。",
    "CATALOG_NETWORK": "BGG 公开文件清单请求失败，请检查网络连接后再试。",
    "LINK_NETWORK": "从 BGG 获取授权下载地址失败，请稍后再试。",
    "TRANSFER_NETWORK": "已取得授权下载地址，但附件传输失败，请检查网络连接后再试。",
    "NO_WINDOW": "Chrome 没有可用的普通窗口，未打开新窗口。",
    "TAB_TAKEN": "临时标签已被选中、移动或改作他用，已停止下载并保留该页。",
    "TAB_CLOSED": "临时标签已关闭，下载中止。",
    "TAB_TIMEOUT": "BGG 文件页加载超时，未取得附件链接。",
    "TAB_CLEANUP": "无法确认临时标签已自动关闭，未完成归档。",
    "CATALOG_DENIED": "BGG 拒绝查询文件清单。",
    "LINK_VERIFY": "BGG 在领取附件链接时要求验证，请在 Chrome 中访问目标文件页完成验证。",
    "LINK_DENIED": "BGG 授权服务拒绝签发附件链接（HTTP 403），未收到附件。",
    "TRANSFER_VERIFY": "BGG 在附件传输时要求验证，请在 Chrome 中访问目标文件页完成验证。",
    "TRANSFER_DENIED": "BGG 下载入口拒绝了本次请求。",
    "STORAGE_DENIED": "附件存储服务拒绝了本次下载，临时链接可能已失效。",
    "DOWNLOAD_LIMIT": "BGG 账号下载额度或频率受限，请稍后再试。",
    "NO_ACCESS": "BGG 未授权本次请求。",
    "NO_FILE": "目标附件已不可用，请用 bgg file 重新核对。",
    "MISMATCH": "游戏、版本、附件名称或下载地址与目标不符，已停止。",
    "UNSUPPORTED": "BGG 未提供可用的后台下载入口，或附件超出 128 MiB。",
    "ERROR": "Chrome 扩展未能完成请求。",
}


def supports_background(status):
    version = status.get("extension_version") or ""
    return (
        status.get("mode") == "background"
        and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}", version) is not None
        and tuple(map(int, version.split("."))) >= (1, 4, 0)
    )


def require_background(status):
    session = status.get("session")
    if session == "disconnected":
        raise ValueError("CLI 已断开，请先运行 bgg login。")
    if session == "unavailable":
        raise ValueError(f"Chrome 扩展未连接，请在已登录 BGG 的 Chrome 中启用 {EXTENSION}。")
    if not supports_background(status):
        raise ValueError(RELOAD_EXTENSION)
    if session == "guest":
        raise ValueError(ERRORS["SIGN_IN"])
    if session == "verification_required":
        raise ValueError(ERRORS["VERIFY"])
    if session != "signed_in":
        raise ValueError("无法确认 BGG 登录状态。")


def _chrome(payload, target=None):
    try:
        response = native.request(payload, target)
    except native.Disconnected:
        if payload["action"] == "status":
            return {"session": "unavailable", "extension": str(EXTENSION)}
        raise ValueError(f"Chrome 扩展未连接，请在已登录 BGG 的 Chrome 中启用 {EXTENSION}。") from None
    if "error" in response:
        raise ValueError(ERRORS.get(response["error"], ERRORS["ERROR"]))
    return response


def _download(info, index, game, target):
    if game and game != info["game_id"]:
        raise ValueError("文件页关联的游戏与 --game 不符，未下载。")
    items = info["attachments"]
    if not index and len(items) > 1:
        raise ValueError("此页有多个版本。请用 bgg file 核对后加 --index 序号。")
    if not 1 <= (index or 1) <= len(items):
        raise ValueError("附件序号超出范围。")
    item = items[(index or 1) - 1]
    file_id, _ = reference(info["url"], "file")
    # 只让支持临时后台标签的扩展执行联网下载。
    require_background(_chrome({"action": "status"}))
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
        raise ValueError("附件内容不完整，未归档。")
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
        raise ValueError("CLI 已断开，运行 bgg login 可重连。")
    if action in ("login", "status"):
        return dict(_chrome({"action": "status"}), via="chrome-extension")
    if action not in ("search", "game", "components", "files", "file", "get"):
        raise ValueError("未知网页操作。")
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
            raise ValueError("BGG 返回的文件页编号不一致。")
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
            raise ValueError("另一个 bgg 网页命令正在运行，请等它结束。") from None
        return _run(action, url, base, **kwargs)
