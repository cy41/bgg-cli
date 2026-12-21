"""从已渲染的 BGG 页面字段整理资料。"""

import re

from .i18n import tr

SITE = "https://boardgamegeek.com"
GAME = re.compile(r"/(boardgame(?:expansion)?)/(\d+)(?:/[^/]+)?$")
YEAR = re.compile(r"\((-?\d{1,4})\)")


def search(rows):
    # 同一条目有缩略图和标题两个链接。忽略页头的历史记录及推荐栏。
    results = {}
    table = False
    for i, row in enumerate(rows):
        text = row["text"]
        if text == "Thumbnail image" or text.startswith("Board Game: "):
            table = True
        m = GAME.fullmatch(row["path"])
        if (
            not table
            or not m
            or text == "Thumbnail image"
            or text.startswith("Board Game: ")
            or not text
        ):
            continue
        year = YEAR.fullmatch(rows[i + 1]["text"]) if i + 1 < len(rows) else None
        number = int(m[2])
        results.setdefault(
            number,
            dict(
                id=number,
                name=text,
                year=int(year[1]) if year else None,
                type=m[1],
                url=SITE + row["path"],
            ),
        )
    return list(results.values())


def files(rows):
    items = []
    next_link = None
    for i, row in enumerate(rows):
        path = row["path"]
        if path.startswith("/files/thing/") and row["text"] == "Next":
            next_link = SITE + path
        match = re.match(r"/filepage/(\d+)(/|$)", path)
        if not match:
            continue
        tail = []
        for x in rows[i + 1 : i + 7]:
            if x["path"] or x["role"] == "Heading":
                break
            tail.append(x["text"])
        dots = [j for j, text in enumerate(tail) if text == "·"]
        language = date = ""
        if len(dots) >= 2:
            language = " ".join(tail[dots[0] + 1 : dots[1]])
            date = " ".join(tail[dots[1] + 1 : dots[1] + 2])
        items.append(
            dict(id=int(match[1]), url=SITE + path, title=row["text"], language=language, date=date)
        )
    return {"items": items, "next": next_link}


def file(view):
    rows = view["rows"]
    # 只认 Files 面包屑旁的游戏，不取站点推荐游戏。
    anchor = next(
        (
            i
            for i, x in enumerate(rows)
            if x["path"].endswith("/files") and x["text"].casefold() == "files"
        ),
        None,
    )
    if anchor is None:
        return None
    game = next((x for x in reversed(rows[:anchor]) if GAME.fullmatch(x["path"])), None)
    if not game or not rows[anchor]["path"].startswith(game["path"] + "/"):
        return None
    rest = rows[anchor + 1 :]
    title = next((x["text"] for x in rest if x["role"] == "Heading"), "")
    language = next(
        (rest[i + 1]["text"] for i, x in enumerate(rest[:-1]) if x["text"] == "Language:"), ""
    )
    items = []
    for i, row in enumerate(rest):
        if row["path"] != "attachment":
            continue
        label = row["text"]
        name = re.sub(r"\s+([A-Za-z0-9]{2,5})$", lambda m: "." + m[1].lower(), label)
        items.append(
            dict(
                index=len(items) + 1,
                name=name,
                label=label,
                date=rest[i - 2]["text"] if i >= 2 else "",
                details=rest[i + 1]["text"] if i + 1 < len(rest) else "",
            )
        )
    if not items and view["state"] == "guest":
        for i, row in enumerate(rest[:-1]):
            if row["role"] == "Heading" and "Download" in rest[i + 1]["text"]:
                items.append(
                    dict(
                        index=len(items) + 1,
                        name=row["text"],
                        label=row["text"],
                        date=rest[i - 1]["text"] if i else "",
                        details=rest[i + 1]["text"],
                    )
                )
    if not items:
        return None
    return dict(
        game_id=int(GAME.fullmatch(game["path"])[2]),
        game=game["text"],
        title=title,
        language=language,
        url=SITE + view["page"],
        attachments=items,
    )


def _components(rows):
    result = []
    active = False
    for row in rows:
        text = row["text"]
        if re.fullmatch(
            r"(?:detailed )?(components|game materials|contents|what.s in the box)\s*:?", text, re.I
        ):
            active = True
            continue
        if row["role"] == "Heading" or re.match(
            r"^(?:\(turn-based\)|online play|microbadges?|honors|awards|links|credits|translations)",
            text,
            re.I,
        ):
            active = False
        if active and row["role"] == "StaticText" and text and text not in result:
            result.append(text)
    return result


def game(rows, number, action):
    hit = next(
        (
            (i, row)
            for i, row in enumerate(rows)
            if i
            and (m := GAME.fullmatch(row["path"]))
            and int(m[2]) == number
            and rows[i - 1]["role"] == "Heading"
        ),
        None,
    )
    if not hit:
        return None
    index, name = hit
    header = dict(name=name["text"], id=number, url=SITE + name["path"])
    if action == "images":
        pictures = {x["path"]: x["text"] for x in rows if x["path"].startswith("/image/")}
        return dict(
            header,
            images=[dict(title=v, url=SITE + k) for k, v in pictures.items()],
            gallery=header["url"] + "/images",
        )
    if action == "components":
        return dict(header, components=_components(rows[index:]), source="BoardGameGeek Community Wiki")

    def field(title, unit):
        start = next(
            (i for i, x in enumerate(rows) if x["role"] == "Heading" and x["text"] == title), None
        )
        values = []
        if start:
            for x in rows[start + 1 : start + 9]:
                if x["role"] == "Heading" or x["text"].startswith(unit):
                    break
                if x["text"] != title:
                    values.append(x["text"])
        return "".join(values)

    def links(kind):
        return list(
            dict.fromkeys(
                x["text"] for x in rows[index:] if x["path"].startswith("/boardgame" + kind + "/")
            )
        )

    year = YEAR.search(rows[index - 1]["text"])
    return dict(
        header,
        year=int(year[1]) if year else None,
        players=field("Number of Players", "Player"),
        playtime=field("Play Time", "Min"),
        mechanics=links("mechanic"),
        categories=links("category"),
        designers=links("designer"),
        publishers=links("publisher"),
    )


IMAGE = re.compile(r"/image/([1-9][0-9]{0,9})(?:/[A-Za-z0-9_%-]+)?/?")


def gallery(rows, number, page):
    """图库用 pageid 翻页，必须等到当前页起止位置与卡片数同时更新。"""
    header = next(
        (i for i, x in enumerate(rows) if x["role"] == "Heading" and x["text"] == "Images"), None
    )
    if header is None:
        return None
    start = next((i for i, x in enumerate(rows[header:], header) if x["text"] == "Showing"), None)
    if start is None or start + 5 >= len(rows):
        return None
    try:
        first, end, total = (int(rows[start + j]["text"].replace(",", "")) for j in (1, 3, 5))
    except ValueError:
        return None
    if (
        first != (page - 1) * 36 + 1
        or not first <= end <= total
        or end != min(first + 35, total)
        or rows[start + 2]["text"] not in ("‐", "-", "–", "to")
        or rows[start + 4]["text"] != "of"
    ):
        return None
    items = {}
    for row in rows[start + 6 :]:
        match = IMAGE.fullmatch(row["path"])
        if not match:
            continue
        image_id = int(match[1])
        if image_id not in items or not items[image_id]["title"]:
            items[image_id] = dict(id=image_id, url=SITE + row["path"], title=row["text"])
    if len(items) != end - first + 1:
        return None
    return dict(
        id=number,
        images=list(items.values()),
        total=total,
        page=page,
        next=page + 1 if end < total else None,
    )


def picture(view, game_id, image_id):
    """只认目标图片详情页面包屑与原图菜单，不从最近浏览推断所属游戏。"""
    rows = view["rows"]
    current = IMAGE.fullmatch(view["page"])
    if not current or int(current[1]) != image_id:
        return None
    start = next(
        (
            i
            for i, x in enumerate(rows)
            if i
            and x["text"] == "Images"
            and x["path"] == rows[i - 1]["path"] + "/images"
            and GAME.fullmatch(rows[i - 1]["path"])
        ),
        None,
    )
    if start is None:
        return None
    if int(GAME.fullmatch(rows[start - 1]["path"])[2]) != game_id:
        raise ValueError(
            tr(
                "Skipped an image that belongs to a different game.",
                "图片所属游戏与指定游戏不符，已跳过。",
            )
        )
    rows = rows[start + 1 :]
    if not any(re.fullmatch(rf".*\bID:\s*{image_id}", x["text"]) for x in rows):
        return None
    size = next(
        (
            re.fullmatch(
                r"original\s*\(([1-9]\d*(?:,\d{3})*)\s*[x×]\s*([1-9]\d*(?:,\d{3})*)\)", x["text"], re.I
            )
            for x in rows
            if x["path"] == "original"
        ),
        None,
    )
    if not size or not view.get("original"):
        return None
    width, height = [int(v.replace(",", "")) for v in size.groups()]
    fields = dict(
        id=image_id,
        url=SITE + view["page"],
        width=width,
        height=height,
        title=next((x["text"] for x in rows if x["role"] == "Image"), ""),
        author=next((x["text"] for x in rows if x["path"] == "author"), ""),
        rights=next((x["text"] for x in rows if x["path"] == "rights" or x["text"].startswith("©")), ""),
        tags=[x["text"] for x in rows if x["path"] == "tag"],
    )
    adjacent = [
        SITE + x["path"]
        for x in rows
        if x["text"] in ("Next Image", "Previous Image") and IMAGE.fullmatch(x["path"])
    ]
    return fields, view["original"], adjacent
