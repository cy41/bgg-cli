"""每款游戏一个目录，以内容区分版本，保留来源与原页码。"""

import fcntl
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import documents
from .i18n import tr
from .web import home, positive

MAX_SIZE = 128 * 1024 * 1024
SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".zip": (b"PK\x03\x04", b"PK\x05\x06"),
    ".xlsx": (b"PK\x03\x04",),
    ".docx": (b"PK\x03\x04",),
    ".pptx": (b"PK\x03\x04",),
}
TEXT = {".txt", ".md", ".markdown", ".csv", ".tsv"}
KINDS = ("rules", "cards", "aid", "errata", "pnp", "image", "other")


def classify(title):
    for kind, pattern in (
        ("errata", r"errata|correction|faq|勘[误誤]|更正|问答"),
        ("pnp", r"print.{0,6}play|p\s*[&n]\s*p|printable|打印|列印"),
        ("rules", r"rule|manual|regel|règle|reglamento|规[则則]|規則|说明书|說明書"),
        ("cards", r"cards?|deck|kart[en]|卡牌|牌表|牌库"),
        ("aid", r"aid|reference|summary|cheat|player mat|quick start|速查|辅助|参考"),
        ("image", r"\.(png|gif|jpe?g|webp)$"),
    ):
        if re.search(pattern, title, re.I):
            return kind
    return "other"


def directory(game):
    return home() / "games" / str(positive(game))


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)


def _check(path, suffix):
    if path.stat().st_size == 0 or path.stat().st_size > MAX_SIZE:
        raise ValueError(tr("The attachment is empty or exceeds 128 MiB.", "附件为空或超过 128 MiB。"))
    with path.open("rb") as f:
        head = f.read(1024)
        if (
            head.removeprefix(b"\xef\xbb\xbf")
            .lstrip()
            .lower()
            .startswith((b"<!doctype html", b"<html", b"<script", b"<head", b"<body"))
        ):
            raise ValueError(
                tr(
                    "Received a web page. Check your sign-in status or direct download URL.",
                    "收到网页，未归档。请检查登录态或下载直链。",
                )
            )
        if suffix in TEXT:
            return
        if suffix not in SIGNATURES:
            raise ValueError(
                tr(
                    "Unsupported format. Use PDF, a common image format, ZIP, Office Open XML, CSV, TSV or plain text.",
                    "不支持此格式。可归档 PDF、常用图片、ZIP、Office Open XML、CSV/TSV 或纯文本。",
                )
            )
        ok = head.startswith(SIGNATURES[suffix])
        if suffix == ".webp":
            ok = ok and head[8:12] == b"WEBP"
        if suffix == ".pdf":
            f.seek(max(0, path.stat().st_size - 4096))
            ok = ok and b"%%EOF" in f.read()
        if not ok:
            raise ValueError(
                tr(
                    "Could not archive the file. The download is incomplete or the signature does not match the extension.",
                    "文件签名与扩展名不符或下载不完整，未归档。",
                )
            )


def entries(game):
    for record in sorted(directory(game).glob("*/source.json")):
        item = json.loads(record.read_text("utf-8"))
        yield dict(item, path=str(record.parent / item["name"]))


def archive(game, source_path, name, origin, kind=None):
    name = re.sub(r"[^\w.() -]", "_", Path(name.replace("\\", "/")).name).strip(" .")
    suffix = Path(name).suffix.lower()
    # 按 UTF-8 字节数留出扩展名空间，避免普通长标题被截断。
    stem = Path(name).stem.encode("utf-8")[:220].decode("utf-8", errors="ignore")
    name = stem.rstrip(" .") + suffix
    folder = directory(game)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not source_path.is_file():
        raise ValueError(tr("Could not find the file to archive.", "找不到要归档的文件。"))
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "file"
        with source_path.open("rb") as src, staged.open("wb") as dest:
            while chunk := src.read(1024 * 1024):
                if dest.tell() + len(chunk) > MAX_SIZE:
                    raise ValueError(
                        tr("Each file must be 128 MiB or smaller.", "单个文件不能超过 128 MiB。")
                    )
                dest.write(chunk)
                digest.update(chunk)
        _check(staged, suffix)
        key = digest.hexdigest()
        target = folder / key
        target.mkdir(exist_ok=True, mode=0o700)
        record = target / "source.json"
        with (folder / ".lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            duplicate = record.exists()
            if duplicate:
                item = json.loads(record.read_text("utf-8"))
            else:
                item = dict(
                    game_id=positive(game),
                    sha256=key,
                    name=name,
                    size=staged.stat().st_size,
                    kind=kind or classify(origin.get("title") or name),
                    sources=[],
                    added=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
            if origin not in item["sources"]:
                item["sources"].append(origin)
            if kind:
                item["kind"] = kind
            file = target / item["name"]
            if not file.exists() or checksum(file) != key:
                os.replace(staged, file)
            write_json(record, item)
    return dict(item, path=str(file), duplicate=duplicate)


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _with_ocr(path, pages):
    """原生文本保持不变。另存识别结果，调用方可随时单独检索原始文字。"""
    from .ocr import recognize

    index = path.parent / "ocr.json"
    if index.exists():
        combined = json.loads(index.read_text("utf-8"))
    else:
        combined = recognize(path, pages)
        if combined:
            write_json(index, combined)
    recognized = {
        i + 1
        for i, text in enumerate(combined)
        if text.strip() and (i >= len(pages) or not pages[i].strip())
    }
    return combined, recognized


def find(game, query, kind=None, limit=10, source=None, use_ocr=False):
    if not query.strip():
        raise ValueError(tr("Enter a search term.", "请提供检索词。"))
    hits, skipped = [], []
    files = [x for x in entries(game) if not kind or x["kind"] == kind]
    if source:
        files = [x for x in files if x["sha256"].startswith(source.lower())]
        if len(files) != 1:
            raise ValueError(
                tr(
                    "The hash prefix must match exactly one file. Run bgg list and specify --source.",
                    "指纹前缀未唯一匹配。请用 bgg list 查看后指定 --source。",
                )
            )
    if not files:
        raise ValueError(
            tr(
                "No matching local files. Use bgg get to download a file or bgg add to import one.",
                "本地没有匹配的资料。用 bgg get 下载，或 bgg add 导入已有文件。",
            )
        )
    for item in files:
        path = Path(item["path"])
        index = path.parent / "pages.json"
        try:
            if checksum(path) != item["sha256"]:
                raise ValueError(
                    tr("The file has changed. Archive it again.", "文件已变化，请重新归档。")
                )
            if index.exists():
                pages = json.loads(index.read_text("utf-8"))
            else:
                pages = documents.extract(path)
                if pages:
                    write_json(index, pages)
            recognized = set()
            if (
                use_ocr
                and path.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg"}
                and (not pages or any(not text.strip() for text in pages))
            ):
                pages, recognized = _with_ocr(path, pages)
            if not pages or not any(s.strip() for s in pages):
                raise ValueError(
                    tr(
                        "No searchable text. This file may be a scan or an image.",
                        "没有可检索文本，可能为扫描件或图片。",
                    )
                )
            for hit in documents.matches(pages, query, limit + 1):
                hits.append(
                    dict(
                        hit,
                        ocr=hit["page"] in recognized,
                        name=item["name"],
                        path=str(path),
                        sha256=item["sha256"],
                        sources=item["sources"],
                    )
                )
        except (ValueError, OSError) as exc:
            skipped.append({"name": item["name"], "reason": str(exc)})
    return {
        "hits": hits[:limit],
        "skipped": skipped,
        "files": len(files),
        "truncated": len(hits) > limit,
    }
