"""归档 BGG 原图，并用独立副本建立离线分类图册。"""

import fcntl
import json
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote, urlsplit

from . import library
from .i18n import tr
from .web import positive

CATEGORIES = {
    "cards": "卡牌",
    "boards": "版图",
    "components": "配件",
    "box": "包装",
    "play": "对局",
    "aids": "规则速查",
    "storage": "收纳",
    "extras": "周边",
    "other": "待分类",
}
_CATEGORY_TERMS = (
    ("storage", r"\b(?:organi[sz]ers?|inserts?|storage|trays?|tuck ?boxes?)\b|收纳|收納|内衬"),
    ("extras", r"\b(?:magazine ad|apparel|t-shirt|mug|promotional poster)\b|周边|海报|海報"),
    (
        "aids",
        r"\b(?:player aids?|quick reference|reference (?:cards?|sheets?))\b|规则速查|玩家辅助|提示卡",
    ),
    ("box", r"\b(?:box(?:es)?|packaging|cover(?: art(?:work)?)?|unboxing)\b|包装|盒[装面盖背]|封面"),
    (
        "play",
        r"\b(?:gameplay|playthrough|in play|game in progress|(?:game |table )?set[ -]?up|playing|first play|end of (?:the )?game|mid-game|two.player game)\b|对局|开局|桌面实拍",
    ),
    ("cards", r"\b(?:cards?|decks?|karten?|cartas?|cartes?)\b|卡牌|卡面|牌面|牌组|纸牌|卡背|牌背"),
    (
        "boards",
        r"\b(?:gameboards?|boards?(?!\s+game\b)|tableau|maps?|spielplan|tablero)\b|版图|板块|玩家板|地图",
    ),
    (
        "components",
        r"\b(?:components?|tokens?|pieces?|cubes?|dice|meeples?|coins?|miniatures?|punchboards?|markers?|trackers?|sculptures?|pawns?|wooden bits?|upgrades?)\b|配件|组件|筹码|指示物|模型|骰子",
    ),
)
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def classify(title: str) -> str:
    """按标题中较明确的描述做初筛。"""
    return next((name for name, pattern in _CATEGORY_TERMS if re.search(pattern, title, re.I)), "other")


def _classify_metadata(metadata):
    category = classify(metadata["title"])
    if category != "other":
        return category
    for tag in metadata.get("tags", ()):
        code = tag.strip().casefold()
        category = code if code in CATEGORIES else classify(tag)
        if category != "other":
            return category
    return "other"


def _category(value):
    if value not in CATEGORIES:
        raise ValueError(tr("Unknown image category.", "未知图片分类。"))
    return value


def _metadata(image):
    try:
        image_id = positive(image["id"])
        width, height = positive(image["width"]), positive(image["height"])
        title, url = image["title"], image["url"]
        if not isinstance(title, str) or not isinstance(url, str):
            raise ValueError
        parsed = urlsplit(url)
        page = re.fullmatch(r"/image/([0-9]+)(?:/[^/]+)?/?", parsed.path)
        if parsed.scheme != "https" or parsed.netloc not in {
            "boardgamegeek.com",
            "www.boardgamegeek.com",
        }:
            raise ValueError
        if not page or positive(page[1]) != image_id or any(ord(char) < 32 for char in url):
            raise ValueError
        result = dict(id=image_id, title=title, url=url, width=width, height=height)
        for key in ("author", "rights"):
            if (text := image.get(key)) is not None:
                if not isinstance(text, str):
                    raise ValueError
                result[key] = text
        if (tags := image.get("tags")) is not None:
            if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
                raise ValueError
            result["tags"] = tags
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            tr(
                "Invalid image metadata. Check the image ID, dimensions and BGG image page.",
                "原图资料无效，请检查图片编号、尺寸和 BGG 详情页。",
            )
        ) from None
    return result


@contextmanager
def _locked(root):
    if root.resolve() != root:
        raise ValueError(
            tr("The image directory cannot be a symbolic link.", "图片目录不能是符号链接。")
        )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = root / ".lock"
    if lock.is_symlink():
        raise ValueError(
            tr("The image directory lock cannot be a symbolic link.", "图片目录锁不能是符号链接。")
        )
    with lock.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _record_directory(root):
    folder = root / ".records"
    if folder.resolve() != folder:
        raise ValueError(
            tr("The image records directory cannot be a symbolic link.", "图片记录目录不能是符号链接。")
        )
    return folder


def _read_record(root, path):
    if path.is_symlink():
        raise ValueError(tr("An image record cannot be a symbolic link.", "图片记录不能是符号链接。"))
    if not path.exists():
        return None
    try:
        item = json.loads(path.read_text("utf-8"))
        if not isinstance(item, dict) or str(_metadata(item)["id"]) != path.stem:
            raise ValueError
        _archive_path(root, item)
        _image_path(root, item)
    except (KeyError, TypeError, ValueError):
        raise ValueError(tr("Invalid image record.", "图片记录无效。")) from None
    return item


def _catalog(root):
    for path in sorted(_record_directory(root).glob("*.json")):
        if item := _read_record(root, path):
            yield item


def _archive_path(root, item):
    name = item["archive_name"]
    if not _DIGEST.fullmatch(item["sha256"]) or name in {"", ".", ".."} or re.search(r"[/\\]", name):
        raise ValueError(tr("Invalid path to the archived image.", "原图归档路径无效。"))
    return root.parent / item["sha256"] / name


def _image_path(root, item):
    if item["suffix"] not in _IMAGE_SUFFIXES or type(item["copy"]) is not int or item["copy"] < 0:
        raise ValueError(tr("Invalid path to the categorized image.", "分类图片路径无效。"))
    stem = f"{item['id']}-{item['sha256'][:12]}"
    if item["copy"]:
        stem += f"-{item['copy']}"
    return root / CATEGORIES[_category(item["category"])] / (stem + item["suffix"])


def _matches(root, path, digest, checks):
    if path not in checks:
        try:
            checks[path] = (
                path.resolve() == path
                and path.is_relative_to(root.parent)
                and path.is_file()
                and library.checksum(path) == digest
            )
        except (OSError, RuntimeError):
            checks[path] = False
    return checks[path]


def _result(root, item):
    return dict(item, path=str(_image_path(root, item)), archive_path=str(_archive_path(root, item)))


def _verified(root):
    checks = {}
    verified, invalid = {}, []
    for item in _catalog(root):
        archive = _archive_path(root, item)
        image = _image_path(root, item)
        digest = item["sha256"]
        if _matches(root, archive, digest, checks) and _matches(root, image, digest, checks):
            verified[item["id"]] = _result(root, item)
        else:
            invalid.append(item["id"])
    return verified, sorted(invalid)


def existing(game):
    """按图片编号返回原图和分类副本的 SHA 均通过校验的记录。"""
    root = library.directory(game) / "images"
    if not root.exists() and not root.is_symlink():
        return {}
    with _locked(root):
        verified, _invalid = _verified(root)
        return verified


def _make_copy(root, item):
    archive = _archive_path(root, item)
    if archive.resolve() != archive or not archive.is_file():
        raise ValueError(
            tr(
                "The archived image is missing. Download the original again.",
                "原图归档缺失，请重新下载原图。",
            )
        )
    while True:
        destination = _image_path(root, item)
        folder = destination.parent
        if folder.resolve() != folder:
            raise ValueError(
                tr("The category directory cannot be a symbolic link.", "分类目录不能是符号链接。")
            )
        folder.mkdir(mode=0o700, exist_ok=True)
        if not destination.exists() and not destination.is_symlink():
            break
        if _matches(root, destination, item["sha256"], {}):
            return
        # 保留可能被用户改过的副本，另选可用文件名。
        item["copy"] += 1
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "image"
        shutil.copyfile(archive, staged)
        if library.checksum(staged) != item["sha256"]:
            raise ValueError(
                tr(
                    "The archived image has changed. Download the original again.",
                    "原图归档已变化，请重新下载原图。",
                )
            )
        os.replace(staged, destination)


def _store(root, record, item, previous):
    _make_copy(root, item)
    record.parent.mkdir(mode=0o700, exist_ok=True)
    library.write_json(record, item)
    if previous:
        old = _image_path(root, previous)
        if old != _image_path(root, item) and _matches(root, old, previous["sha256"], {}):
            old.unlink(missing_ok=True)
    return _result(root, item)


def save(game, source_path, image, category=None):
    """按内容归档原图，保留 BGG 来源，再建立分类副本。"""
    metadata = _metadata(image)
    if category is not None:
        _category(category)
    suffix = source_path.suffix.lower()
    if suffix not in _IMAGE_SUFFIXES:
        raise ValueError(
            tr(
                "Original images must be PNG, JPEG, WebP or GIF files.",
                "仅支持 PNG、JPEG、WebP 或 GIF 原图。",
            )
        )
    root = library.directory(game) / "images"
    with _locked(root):
        record = _record_directory(root) / f"{metadata['id']}.json"
        previous = _read_record(root, record)
        selected = (
            category
            if category is not None
            else (previous["category"] if previous else _classify_metadata(metadata))
        )
        origin = {key: value for key, value in metadata.items() if key != "id"}
        origin.update(type="bgg-image", image_id=metadata["id"])
        archive = library.archive(game, source_path, f"{metadata['id']}{suffix}", origin, kind="image")
        reviewed = bool(
            category
            or (previous and previous.get("reviewed") and previous["sha256"] == archive["sha256"])
        )
        item = dict(
            metadata,
            category=selected,
            reviewed=reviewed,
            suffix=suffix,
            copy=0,
            sha256=archive["sha256"],
            archive_name=archive["name"],
        )
        return dict(_store(root, record, item, previous), duplicate=archive["duplicate"])


def recategorize(game, image_id, category):
    """离线调整分类，原图与来源记录保留在原归档。"""
    image_id = positive(image_id)
    category = _category(category)
    root = library.directory(game) / "images"
    with _locked(root):
        record = _record_directory(root) / f"{image_id}.json"
        previous = _read_record(root, record)
        if previous is None:
            raise ValueError(tr("No image found with this ID.", "未找到此图片编号。"))
        item = dict(previous, category=category, copy=0, reviewed=True)
        if not _matches(root, _archive_path(root, item), item["sha256"], {}):
            raise ValueError(
                tr(
                    "The archived image is missing or has changed. Download the original again.",
                    "原图归档已缺失或变化，请重新下载原图。",
                )
            )
        return _store(root, record, item, previous)


def _entry(item):
    title = escape(item["title"] or f"图片 {item['id']}")
    category = item["category"]
    category_label = CATEGORIES[category]
    path = quote(item["path"])
    author = escape(item.get("author", ""))
    tags = escape(" ".join(item.get("tags", ())))
    rights = escape(item.get("rights", ""))
    url = escape(item["url"])
    return (
        f'<article data-category="{category}" data-tags="{tags}" data-rights="{rights}">'
        f'<a class="preview" href="{path}"><img src="{path}" loading="lazy" decoding="async" '
        f'width="{item["width"]}" height="{item["height"]}" alt="{title}"></a>'
        f'<div class="info"><div class="meta"><b>{category_label}</b> '
        f"<span>{item['width']} × {item['height']}</span></div>"
        f'<h2 title="{title}">{title}</h2><div class="bottom"><span>{author}</span>'
        f'<a href="{url}" rel="noreferrer" target="_blank">BGG #{item["id"]} ↗</a></div></div></article>'
    )


def _html(game, items, counts):
    options = "".join(
        f'<button aria-pressed="false" data-kind="{code}">{label}<span>{counts[code]}</span></button>'
        for code, label in CATEGORIES.items()
        if counts[code]
    )
    title = "原图册"
    if items:
        path = urlsplit(items[0]["url"]).path.strip("/").split("/")
        if len(path) == 3:
            title = path[2].replace("-", " ").title()
    template = Template(Path(__file__).with_name("gallery.html").read_text("utf-8"))
    return template.substitute(
        game=game,
        title=escape(title),
        total=len(items),
        options=options,
        articles="".join(map(_entry, items)),
    )


def build(game):
    """将已核验的图片写成可搬移的离线图册与清单。"""
    game = positive(game)
    root = library.directory(game) / "images"
    with _locked(root):
        verified, invalid = _verified(root)
        counts = dict.fromkeys(CATEGORIES, 0)
        items = []
        for image_id in sorted(verified):
            item = verified[image_id]
            counts[item["category"]] += 1
            fields = (
                "id",
                "title",
                "url",
                "width",
                "height",
                "author",
                "tags",
                "rights",
                "category",
                "sha256",
            )
            row = {key: item[key] for key in fields if key in item}
            items.append(
                dict(
                    row,
                    reviewed=item.get("reviewed", False),
                    path=Path(item["path"]).relative_to(root).as_posix(),
                )
            )
        groups = {}
        for row in items:
            groups.setdefault(row["sha256"], []).append(row["id"])
        stats = dict(
            count=len(items),
            unique_count=len(groups),
            counts=counts,
            reviewed=sum(bool(row["reviewed"]) for row in items),
            duplicate_groups=[ids for ids in groups.values() if len(ids) > 1],
        )
        index = root / "index.html"
        manifest = root / "manifest.json"
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged_index = Path(tmp) / "index.html"
            staged_index.write_text(_html(game, items, counts), "utf-8")
            staged_manifest = Path(tmp) / "manifest.json"
            library.write_json(staged_manifest, dict(stats, game_id=game, images=items))
            os.replace(staged_index, index)
            os.replace(staged_manifest, manifest)
        return dict(stats, index=str(index), manifest=str(manifest), invalid=invalid)
