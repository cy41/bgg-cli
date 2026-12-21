"""BoardGameGeek XML API2 客户端。"""

from __future__ import annotations

import fcntl
import os
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

from .i18n import tr

_SITE = "https://boardgamegeek.com"
_GAME_TYPES = ("boardgame", "boardgameexpansion")
_REQUEST_INTERVAL = 5
_TIMEOUT = 12
_ATTEMPTS = 3
_MAX_RETRY_WAIT = 15
_RETRYABLE = {202, 429, 500, 502, 503, 504}
_MAX_XML_SIZE = 16 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_NoRedirect())


def _token() -> str:
    return os.environ.get("BGG_TOKEN", "").strip()


def token_configured() -> bool:
    return bool(_token())


def _pace() -> None:
    """用文件锁在多个 CLI 进程之间共享请求时间。"""
    try:
        home = Path(os.environ.get("BGG_HOME") or "~/.local/share/bgg-cli").expanduser()
        home.mkdir(parents=True, exist_ok=True)
        with (home / "api-last-request").open("a+", encoding="ascii") as clock:
            fcntl.flock(clock.fileno(), fcntl.LOCK_EX)
            clock.seek(0)
            try:
                last = float(clock.read(64))
            except ValueError:
                last = 0
            delay = min(_REQUEST_INTERVAL, last + _REQUEST_INTERVAL - time.time())
            if delay > 0:
                time.sleep(delay)
            clock.seek(0)
            clock.truncate()
            clock.write(f"{time.time():.6f}\n")
    except (OSError, RuntimeError):
        raise ValueError(
            tr(
                "Could not save the BGG request time. Set BGG_HOME to a writable directory.",
                "无法保存 BGG 请求时间。请将 BGG_HOME 指向可写目录。",
            )
        ) from None


def _retry_after(value: str | None) -> float:
    if not value:
        return 0
    try:
        return int(value)
    except ValueError:
        try:
            return parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, OverflowError, OSError):
            return 0


def _http_message(status: int) -> str:
    if status in (401, 403):
        return tr(
            f"BGG rejected authentication (HTTP {status}). Check that BGG_TOKEN belongs to an approved app.",
            f"BGG 拒绝了身份验证（HTTP {status}）。请检查 BGG_TOKEN 是否来自已获批的应用。",
        )
    if 300 <= status < 400:
        return tr(
            f"The BGG API requested a redirect (HTTP {status}). Try again later.",
            f"BGG 接口要求跳转（HTTP {status}）。请稍后重试。",
        )
    if status == 202:
        return tr(
            "BGG is still preparing the results. Try again later.", "BGG 仍在准备数据。请稍后重试。"
        )
    if status == 429:
        return tr(
            "BGG rate limit reached (HTTP 429). Wait a moment and try again.",
            "BGG 限制了请求频率（HTTP 429）。请等待片刻再试。",
        )
    if status == 400:
        return tr(
            "BGG rejected the query (HTTP 400). Check the search terms or game ID.",
            "BGG 拒绝了查询（HTTP 400）。请检查关键词或游戏编号。",
        )
    return tr(f"BGG returned HTTP {status}. Try again later.", f"BGG 返回 HTTP {status}。请稍后重试。")


def _read_xml(response) -> ET.Element:
    data = response.read(_MAX_XML_SIZE + 1)
    if len(data) > _MAX_XML_SIZE:
        raise ValueError(
            tr(
                "The BGG response was too large. Narrow your query and try again.",
                "BGG 返回的数据过大。请缩小查询范围后重试。",
            )
        )
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError):
        raise ValueError(
            tr(
                "Could not read the XML response from BGG. Try again later.",
                "BGG 返回的 XML 无法读取。请稍后重试。",
            )
        ) from None
    if root.tag != "items" or root.find("error") is not None:
        raise ValueError(
            tr("BGG returned unexpected data. Try again later.", "BGG 返回了异常数据。请稍后重试。")
        )
    return root


def _request(endpoint: str, params: dict) -> ET.Element:
    token = _token()
    if not token:
        raise ValueError(
            tr(
                "Set BGG_TOKEN to a token from an approved BoardGameGeek app.",
                "请设置 BGG_TOKEN，使用在 BoardGameGeek 已获批应用下创建的令牌。",
            )
        )
    if not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError(
            tr(
                "Invalid BGG_TOKEN format. Copy the token from your BoardGameGeek app settings again.",
                "BGG_TOKEN 格式有误。请从 BoardGameGeek 应用设置重新复制令牌。",
            )
        )
    request = Request(
        f"{_SITE}/xmlapi2/{endpoint}?{urlencode(params)}",
        headers={"Accept": "application/xml", "User-Agent": "bgg-cli"},
    )
    request.add_unredirected_header("Authorization", f"Bearer {token}")

    for attempt in range(_ATTEMPTS):
        _pace()
        retry_after = None
        try:
            with _OPENER.open(request, timeout=_TIMEOUT) as response:
                if response.status == 200:
                    return _read_xml(response)
                status = response.status
                retry_after = response.headers.get("Retry-After")
        except HTTPError as error:
            status = error.code
            if error.headers is not None:
                retry_after = error.headers.get("Retry-After")
            error.close()
        except (OSError, HTTPException) as error:
            status = None
            reason = error.reason if isinstance(error, URLError) else error
            if isinstance(reason, TimeoutError):
                message = tr(
                    "The connection to BGG timed out. Check your network and try again.",
                    "连接 BGG 超时。请检查网络后重试。",
                )
            else:
                message = tr(
                    "Could not connect to BGG. Check your network and try again.",
                    "无法连接 BGG。请检查网络后重试。",
                )

        if status is not None:
            message = _http_message(status)
            if status not in _RETRYABLE:
                raise ValueError(message)
        delay = max(_REQUEST_INTERVAL * (attempt + 1), _retry_after(retry_after))
        if attempt + 1 == _ATTEMPTS or delay > _MAX_RETRY_WAIT:
            raise ValueError(message)
        time.sleep(delay)


def _value(item: ET.Element, path: str) -> str | None:
    field = item.find(path)
    return field.get("value") if field is not None else None


def _number(value: str | None) -> int | None:
    try:
        return int(value or "0") or None
    except ValueError:
        return None


def _name(item: ET.Element) -> str | None:
    return _value(item, "name[@type='primary']") or _value(item, "name")


def _summary(item: ET.Element) -> dict:
    game_id, name = _number(item.get("id")), _name(item)
    game_type = item.get("type", "boardgame")
    if game_id is None or game_id < 1 or not name:
        raise ValueError(
            tr(
                "BGG returned an entry without a valid name or ID. Try again later.",
                "BGG 返回的条目缺少有效名称或编号。请稍后重试。",
            )
        )
    route = "boardgameexpansion" if game_type == "boardgameexpansion" else "boardgame"
    return {
        "id": game_id,
        "name": name,
        "year": _number(_value(item, "yearpublished")),
        "type": game_type,
        "url": f"{_SITE}/{route}/{game_id}",
    }


def _links(item: ET.Element, kind: str) -> list[str]:
    links = item.findall(f"link[@type='boardgame{kind}']")
    return list(dict.fromkeys(value for link in links if (value := link.get("value"))))


def _version(item: ET.Element) -> dict:
    return {
        "id": _number(item.get("id")),
        "name": _name(item) or "",
        "year": _number(_value(item, "yearpublished")),
        "languages": _links(item, "language"),
        "publishers": _links(item, "publisher"),
    }


def search(query: str, exact: bool = False) -> list[dict]:
    query = query.strip()
    if not query:
        raise ValueError(tr("Enter a game name or search term.", "请输入桌游名称或关键词。"))
    params = {"query": query, "type": ",".join(_GAME_TYPES)}
    if exact:
        params["exact"] = "1"
    return [_summary(item) for item in _request("search", params).findall("item")]


def game(game_id: int) -> dict:
    if type(game_id) is not int or game_id < 1:
        raise ValueError(
            tr("Enter a positive integer for the BGG game ID.", "请输入正整数 BGG 游戏编号。")
        )
    root = _request("thing", {"id": game_id, "type": ",".join(_GAME_TYPES), "versions": "1"})
    item = root.find(f"item[@id='{game_id}']")
    if item is None:
        raise ValueError(
            tr(
                f"BGG found no game or expansion with ID {game_id}.",
                f"BGG 未找到编号 {game_id} 的桌游或扩展。",
            )
        )
    image = (item.findtext("image") or "").strip()
    if image.startswith("//"):
        image = "https:" + image
    return {
        **_summary(item),
        "players": {
            "min": _number(_value(item, "minplayers")),
            "max": _number(_value(item, "maxplayers")),
        },
        "playtime": {
            "min": _number(_value(item, "minplaytime")),
            "max": _number(_value(item, "maxplaytime")),
            "typical": _number(_value(item, "playingtime")),
        },
        "mechanics": _links(item, "mechanic"),
        "categories": _links(item, "category"),
        "designers": _links(item, "designer"),
        "publishers": _links(item, "publisher"),
        "image": image or None,
        "versions": [_version(version) for version in item.findall("versions/item")],
    }
