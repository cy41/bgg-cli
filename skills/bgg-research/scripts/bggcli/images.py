"""从游戏概览或分页图库中选图，逐个核对下载菜单并保留原图。"""

import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from . import gallery, library, originals, pages, public, web
from .i18n import tr


def catalog(game, url, page=None, all_pages=False):
    with public.Reader() as reader:
        return _catalog(reader, game, url, page, all_pages)


def _catalog(reader, game, url, page, all_pages):
    data = reader.read("images", url, game)
    if not page and not all_pages:
        for item in data["images"]:
            item["id"] = web.positive(urlsplit(item["url"]).path.split("/")[2])
        return dict(data, scope="overview")
    current = page or 1
    collected = {}
    while True:
        target = data["gallery"] + f"?pageid={current}"
        try:
            result = reader.read("gallery", target, game, current)
        except public.Unavailable as exc:
            raise public.Unavailable(
                tr(f"Gallery page {current} · {exc}", f"图库第 {current} 页 · {exc}")
            ) from None
        # BGG 先刷新页码，再替换上一页的 36 张缩略图。
        for _ in range(3):
            if not any(x["id"] in collected for x in result["images"]):
                break
            time.sleep(1)
            result = reader.read("gallery", target, game, current)
        for item in result["images"]:
            collected.setdefault(item["id"], item)
        if not all_pages or not result["next"]:
            break
        current = result["next"]
    if all_pages and len(collected) != result["total"]:
        raise ValueError(
            tr(
                f"Gallery changed. Verified {len(collected)} of {result['total']} images. Try again.",
                f"图库翻页时总数或排序有变化，仅确认 {len(collected)} / {result['total']} 张，请重试。",
            )
        )
    return dict(
        data,
        scope="all" if all_pages else "page",
        page=current,
        total=result["total"],
        next=result["next"],
        images=list(collected.values()),
    )


def _single(value):
    if str(value).isascii() and str(value).isdigit():
        number = web.positive(value)
        path = f"/image/{number}"
    else:
        split = urlsplit(value)
        match = pages.IMAGE.fullmatch(split.path)
        if (
            split.scheme != "https"
            or split.netloc not in {"boardgamegeek.com", "www.boardgamegeek.com"}
            or not match
        ):
            raise ValueError(
                tr(
                    "Enter a BGG image ID or a URL like https://boardgamegeek.com/image/…",
                    "请输入 BGG 图片编号或 https://boardgamegeek.com/image/… 链接。",
                )
            )
        number, path = web.positive(match[1]), split.path
    return dict(id=number, url=web.SITE + path, title="")


def _checked(item):
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("url"), str)
        or not isinstance(item.get("title"), str)
        or type(item.get("id")) is not int
    ):
        raise ValueError(tr("Check the image source and ID.", "请检查图片来源和编号。"))
    expected = _single(item["url"])
    if expected["url"] != item["url"] or expected["id"] != item["id"]:
        raise ValueError(
            tr("The image page does not match the image ID.", "图片详情页与图片编号不匹配。")
        )
    return dict(expected, title=item["title"])


def _pending(game):
    return library.directory(game) / ".images-selection.json"


def _save_plan(game, items):
    path = _pending(game)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    library.write_json(path, {"id": game, "images": [_checked(x) for x in items]})


def _resume(game):
    path = _pending(game)
    if not path.is_file() or path.is_symlink():
        raise ValueError(
            tr(
                "No download list to resume. Select images to download first.",
                "没有待续传的图片清单，请先选择下载范围。",
            )
        )
    try:
        data = json.loads(path.read_text("utf-8"))
        if data["id"] != game or not isinstance(data["images"], list):
            raise ValueError
        return [_checked(x) for x in data["images"]]
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            tr(
                "The local download list is incomplete. Select the images again.",
                "本地图片清单不完整，请重新选择下载范围。",
            )
        ) from None


def _save_one(reader, game, item):
    number = item["id"]
    info, original, _ = reader.read("picture", item["url"], game, image_id=number)
    if not info["title"]:
        info["title"] = item["title"]
    with TemporaryDirectory() as tmp:
        path, width, height = originals.fetch(original, number, Path(tmp))
        if (width, height) != (info["width"], info["height"]):
            raise ValueError(
                tr(
                    f"Image size differs from BGG. Downloaded {width} × {height} pixels.",
                    f"原图像素与下载菜单不符，实测 {width} × {height}。",
                )
            )
        return gallery.save(game, path, info)


def download(game, items, report=False):
    known = gallery.existing(game)
    failed = []
    cached = sum(item["id"] in known for item in items)
    pending = sorted((item for item in items if item["id"] not in known), key=lambda x: x["id"])
    downloaded = consecutive = 0
    with public.Reader() as reader:
        for i, item in enumerate(pending, cached + 1):
            number = item["id"]
            if report:
                print(f"[{i}/{len(items)}] #{number}", file=sys.stderr, flush=True)
            try:
                _checked(item)
                known[number] = _save_one(reader, game, item)
                downloaded += 1
                consecutive = 0
            except ValueError as exc:
                failed.append(dict(id=number, url=item["url"], reason=str(exc)))
                if report:
                    print(str(exc), file=sys.stderr, flush=True)
                consecutive += 1
                if isinstance(exc, (originals.Blocked, public.Unavailable)) or consecutive >= 3:
                    break
            if downloaded and downloaded % 36 == 0:
                gallery.build(game)
    result = gallery.build(game)
    if len(items) == 1 and items[0]["id"] in known:
        result["image"] = known[items[0]["id"]]
    return dict(
        result,
        selected=len(items),
        cached=cached,
        downloaded=downloaded,
        failed=failed,
        remaining=len(items) - downloaded - cached - len(failed),
        ok=not failed and not result.get("invalid"),
    )


def select(game, url, args):
    """命令行入口。先确定抓取范围，再处理本地或网络操作。"""
    if args.progress:
        if args.download or args.match or args.limit:
            raise ValueError(
                tr(
                    "Use --progress without --download, --match or --limit.",
                    "检查进度时不能同时指定下载或筛选。",
                )
            )
        planned = {item["id"] for item in _resume(game)}
        known = gallery.existing(game)
        valid = planned.intersection(known)
        return dict(
            scope="progress",
            id=game,
            selected=len(planned),
            verified=len(valid),
            reviewed=sum(bool(known[n].get("reviewed")) for n in valid),
            missing=sorted(planned - valid),
            plan=str(_pending(game)),
        )
    if args.review:
        from . import review

        if args.download or args.match or args.limit:
            raise ValueError(
                tr(
                    "Use --review without --download, --match or --limit.",
                    "查看缩略图时无需下载或筛选标题。",
                )
            )
        return dict(
            review.sheets(game, None if args.review == "all" else args.review), id=game, scope="review"
        )
    if args.resume:
        if args.match or args.limit:
            raise ValueError(
                tr(
                    "Resume uses the previous selection. Omit --match and --limit.",
                    "续传将沿用上次选图范围，无需 --match 或 --limit。",
                )
            )
        return dict(download(game, _resume(game), report=not args.json), id=game, scope="resume")
    if args.local or args.categorize:
        if args.download or args.match or args.limit:
            raise ValueError(
                tr(
                    "Omit --download, --match and --limit for local operations.",
                    "本地操作不需要 --download、--match 或 --limit。",
                )
            )
        if args.categorize:
            number, category = args.categorize
            numbers = {web.positive(part) for part in number.split(",")}
            if numbers.difference(gallery.existing(game)):
                raise ValueError(
                    tr(
                        "A selected image is missing or failed verification. Run with --local first.",
                        "指定图片缺失或校验失败，请先运行 --local。",
                    )
                )
            for image_id in numbers:
                gallery.recategorize(game, image_id, category)
        result = gallery.build(game)
        return dict(result, id=game, scope="local", ok=not result.get("invalid"))
    if args.image:
        items = [_single(args.image)]
        if args.match or args.limit:
            raise ValueError(
                tr("Use --image without --match or --limit.", "指定单图时无需 --match 或 --limit。")
            )
        data = dict(id=game, scope="single", images=items)
    else:
        data = catalog(game, url, args.page, args.all)
        items = data["images"]
    if args.match:
        items = [item for item in items if args.match.casefold() in item["title"].casefold()]
    if args.limit:
        items = items[: args.limit]
    if args.download or args.image:
        if not items:
            raise ValueError(
                tr(
                    "No matching images. Check the title filter or page number.",
                    "范围内没有匹配图片，请检查标题或页码。",
                )
            )
        if not args.image:
            _save_plan(game, items)
        result = download(game, items, report=not args.json)
        return dict(result, id=game, scope=data["scope"], total=data.get("total", len(data["images"])))
    return dict(data, images=items, source="BoardGameGeek", via="webkit")
