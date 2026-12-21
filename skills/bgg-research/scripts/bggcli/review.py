"""为已经核验的本地原图生成离线联系表。"""

import fcntl
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from . import gallery, library
from .i18n import tr

_SOURCE = Path(__file__).resolve().with_name("review.swift")
_BINARY = _SOURCE.parents[1] / "output" / "bin" / "review"
_PAGE_SIZE = 36
_PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
_PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"
_DIMENSIONS = struct.pack(">II", 1200, 1068)


def _command():
    if sys.platform != "darwin":
        raise ValueError(
            tr("Generating contact sheets requires macOS AppKit.", "生成联系表需要 macOS AppKit。")
        )
    if (
        _BINARY.is_file()
        and os.access(_BINARY, os.X_OK)
        and _BINARY.stat().st_mtime_ns >= _SOURCE.stat().st_mtime_ns
    ):
        return [str(_BINARY)]
    if (swift := shutil.which("swift")) and _SOURCE.is_file():
        return [swift, str(_SOURCE)]
    raise ValueError(
        tr(
            "Contact sheet tool not found. Check the macOS Swift toolchain.",
            "找不到联系表工具，请检查 macOS Swift 工具链。",
        )
    )


def _valid_png(path):
    if path.is_symlink():
        return False
    try:
        with path.open("rb") as handle:
            if handle.read(24) != _PNG_HEADER + _DIMENSIONS:
                return False
            handle.seek(-len(_PNG_END), os.SEEK_END)
            return handle.read() == _PNG_END
    except OSError:
        return False


def _destination(root, index, items, renderer):
    keys = [[item["id"], item["sha256"], gallery.CATEGORIES[item["category"]]] for item in items]
    fingerprint = hashlib.sha256(json.dumps([renderer, keys], ensure_ascii=False).encode("utf-8"))
    return root / f"{index:03d}-{fingerprint.hexdigest()}.png"


def _render(root, needed):
    with tempfile.TemporaryDirectory(dir=root) as folder:
        temporary = Path(folder)
        batches = []
        for destination, items in needed:
            images = [
                {
                    "id": item["id"],
                    "category": gallery.CATEGORIES[item["category"]],
                    "path": item["archive_path"],
                }
                for item in items
            ]
            batches.append(dict(output=str(temporary / destination.name), images=images))
        try:
            subprocess.run(
                _command(),
                input=json.dumps(batches, ensure_ascii=False).encode("utf-8"),
                capture_output=True,
                check=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            raise ValueError(tr("Contact sheet generation timed out.", "生成联系表超时。")) from None
        except (OSError, subprocess.SubprocessError):
            raise ValueError(
                tr(
                    "Could not generate contact sheets. Check that the local images open normally.",
                    "无法生成联系表，请检查本地图片是否可打开。",
                )
            ) from None
        if any(not _valid_png(temporary / destination.name) for destination, _ in needed):
            raise ValueError(tr("Contact sheet generation was incomplete.", "联系表生成不完整。"))
        for destination, _ in needed:
            os.replace(temporary / destination.name, destination)


def sheets(game, category=None):
    """按原图 ID 排序，每页最多 36 张，返回 PNG 的绝对路径。"""
    if category is not None and category not in gallery.CATEGORIES:
        raise ValueError(tr("Unknown image category.", "未知图片分类。"))
    verified = gallery.existing(game)
    images = [
        verified[key]
        for key in sorted(verified)
        if category is None or verified[key]["category"] == category
    ]
    if not images:
        return dict(pages=[], count=0)

    root = library.directory(game) / "images" / ".review"
    if root.resolve() != root:
        raise ValueError(
            tr("The contact sheet directory cannot be a symbolic link.", "联系表目录不能是符号链接。")
        )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = root / ".lock"
    if lock.is_symlink():
        raise ValueError(
            tr(
                "The contact sheet directory lock cannot be a symbolic link.",
                "联系表目录锁不能是符号链接。",
            )
        )
    with lock.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        renderer = library.checksum(_SOURCE)
        pages, needed = [], []
        for offset in range(0, len(images), _PAGE_SIZE):
            items = images[offset : offset + _PAGE_SIZE]
            destination = _destination(root, offset // _PAGE_SIZE + 1, items, renderer)
            pages.append(str(destination))
            if not _valid_png(destination):
                needed.append((destination, items))
        if needed:
            _render(root, needed)
    return dict(pages=pages, count=len(images))
