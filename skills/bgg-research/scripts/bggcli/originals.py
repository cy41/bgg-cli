"""下载 BGG 页面明确提供的原尺寸图片。"""

import os
import re
import subprocess
import tempfile
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

from . import direct, library
from .i18n import tr

_ORIGINAL = re.compile(
    r"https://cf\.geekdo-images\.com/[A-Za-z0-9_-]+__original/img/"
    r"[A-Za-z0-9_-]+={0,2}/0x0/(?:filters:format\((?:jpeg|jpg|png|gif|webp)\)/)?"
    r"pic([1-9][0-9]{0,9})\.(?:jpeg|jpg|png|gif|webp)"
)
_TYPES = {
    "image/jpeg": (".jpg", "jpeg"),
    "image/png": (".png", "png"),
    "image/gif": (".gif", "gif"),
    "image/webp": (".webp", "webp"),
}
_MAX_SIZE = library.MAX_SIZE
_SOCKET_TIMEOUT = 12
_DOWNLOAD_TIMEOUT = 45
_INSPECTION_TIMEOUT = 10
_SIZE_ERROR = ("The original BGG image is empty or larger than 128 MiB.", "BGG 原图为空或超过 128 MiB。")
_IMAGE_ERROR = (
    "The original BGG image has an invalid format or is incomplete.",
    "BGG 原图的格式无效或图片不完整。",
)


class Blocked(ValueError):
    """CDN 拒绝或限制请求，应停止本批下载。"""


class _CDNHTTPS(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(direct._PublicHTTPS, request)


_OPENER = build_opener(ProxyHandler({}), _CDNHTTPS(), direct._NoRedirect())


def valid(url: str, image_id: int) -> bool:
    """仅接受与图片编号对应的官方原尺寸链接。"""
    match = _ORIGINAL.fullmatch(url) if isinstance(url, str) else None
    return match is not None and match[1] == str(image_id)


def _http_failure(status: int) -> ValueError:
    if status in (403, 429):
        return Blocked(
            tr(
                f"The BGG image CDN denied or rate-limited the request (HTTP {status}).",
                f"BGG 原图 CDN 拒绝或限制了请求（HTTP {status}）。",
            )
        )
    return ValueError(
        tr(
            f"Could not download the original BGG image (HTTP {status}).",
            f"BGG 原图下载未完成（HTTP {status}）。",
        )
    )


def _dimensions(path: Path, image_format: str) -> tuple[int, int]:
    try:
        result = subprocess.run(
            [
                "/usr/bin/sips",
                "-g",
                "format",
                "-g",
                "pixelWidth",
                "-g",
                "pixelHeight",
                str(path.absolute()),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=_INSPECTION_TIMEOUT,
        )
        properties = dict(
            re.findall(r"^\s*(format|pixelWidth|pixelHeight): ([^\n]+)$", result.stdout, re.M)
        )
        width = int(properties["pixelWidth"])
        height = int(properties["pixelHeight"])
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        raise ValueError(tr(*_IMAGE_ERROR)) from None
    if properties["format"] != image_format or width <= 0 or height <= 0:
        raise ValueError(tr(*_IMAGE_ERROR))
    return width, height


def _copy(response, output, deadline):
    length = response.length
    if length is not None and not 0 < length <= _MAX_SIZE:
        raise ValueError(tr(*_SIZE_ERROR))
    written = 0
    while block := response.read1(min(1024 * 1024, _MAX_SIZE + 1 - written)):
        if time.monotonic() > deadline:
            raise ValueError(
                tr(
                    "The original image download timed out. Try again later.",
                    "BGG 原图下载超时，请稍后重试。",
                )
            )
        written += len(block)
        if written > _MAX_SIZE:
            raise ValueError(tr(*_SIZE_ERROR))
        output.write(block)
    if time.monotonic() > deadline:
        raise ValueError(
            tr(
                "The original image download timed out. Try again later.",
                "BGG 原图下载超时，请稍后重试。",
            )
        )
    if not written:
        raise ValueError(tr(*_SIZE_ERROR))
    if length is not None and written != length:
        raise ValueError(tr(*_IMAGE_ERROR))


def _verify(path, suffix, image_format):
    library._check(path, suffix)
    ending = {".jpg": b"\xff\xd9", ".png": b"\x00\x00\x00\x00IEND\xaeB`\x82", ".gif": b";"}.get(suffix)
    try:
        with path.open("rb") as source:
            if ending:
                source.seek(-len(ending), os.SEEK_END)
                complete = source.read() == ending
            else:
                source.seek(4)
                complete = 8 + int.from_bytes(source.read(4), "little") == path.stat().st_size
    except OSError:
        raise ValueError(tr(*_IMAGE_ERROR)) from None
    if not complete:
        raise ValueError(tr(*_IMAGE_ERROR))
    return _dimensions(path, image_format)


def fetch(url: str, image_id: int, folder: Path) -> tuple[Path, int, int]:
    """保留原始图片字节，返回本地文件及像素尺寸。"""
    if not valid(url, image_id):
        raise ValueError(
            tr(
                "The original BGG image URL is invalid or the image ID does not match.",
                "BGG 原尺寸链接无效或图片编号不匹配。",
            )
        )
    deadline = time.monotonic() + _DOWNLOAD_TIMEOUT
    staged = None
    try:
        request = Request(url, headers={"Accept": "image/jpeg, image/png, image/webp, image/gif"})
        with _OPENER.open(request, timeout=_SOCKET_TIMEOUT) as response:
            if response.status != 200:
                raise _http_failure(response.status)
            if response.headers.get("CF-Mitigated", "").strip().lower() == "challenge":
                raise Blocked(
                    tr(
                        "Download stopped. The BGG image CDN requires verification.",
                        "BGG 原图 CDN 要求验证，已停止下载。",
                    )
                )
            media_type = response.headers.get_content_type()
            encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
            if media_type not in _TYPES or encoding != "identity":
                raise ValueError(tr(*_IMAGE_ERROR))
            suffix, image_format = _TYPES[media_type]
            with tempfile.NamedTemporaryFile(dir=folder, suffix=suffix, delete=False) as output:
                staged = Path(output.name)
                _copy(response, output, deadline)
        width, height = _verify(staged, suffix, image_format)
        target = folder / f"pic{image_id}{suffix}"
        staged.replace(target)
        return target, width, height
    except HTTPError as error:
        error.close()
        raise _http_failure(error.code) from None
    except (OSError, HTTPException):
        raise ValueError(
            tr(
                "Could not download the original BGG image. Check your network and try again.",
                "BGG 原图下载未完成，请检查网络后重试。",
            )
        ) from None
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
