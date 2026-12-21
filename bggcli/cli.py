"""bgg 命令行入口。"""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode

from . import api, cards, gallery, images, library, public, setup
from .web import RELOAD_EXTENSION, SITE, browser, home, positive, reference, supports_background


def parser():
    p = argparse.ArgumentParser(
        prog="bgg", description="查桌游、归档附件、按页查规则。所有命令均可加 --json。"
    )
    p.add_argument("--json", action="store_true", help="输出 JSON，也适用于子命令后")
    p.add_argument("--version", action="store_true", help="显示当前安装版本")
    commands = p.add_subparsers(dest="cmd", metavar="命令")

    def cmd(name, help_text):
        return commands.add_parser(name, help=help_text, description=help_text)

    sub = cmd("setup", "注册 Chrome 本机通信或安装 Codex Skill")
    sub.add_argument("component", choices=("chrome", "skill"), help="两项可单独安装")
    cmd("login", "重连 CLI 并在后台核对 Chrome 中的 BGG 会话")
    cmd("status", "检查 Chrome 中的 BGG 登录和 XML API 配置")
    cmd("logout", "断开 CLI 对 Chrome 的访问，保留浏览器里的登录")
    for action, help_text in [("search", "按名称搜索桌游及扩展"), ("game", "查游戏资料和机制")]:
        sub = cmd(action, help_text)
        if action == "search":
            sub.add_argument("query", metavar="游戏名")
            sub.add_argument("--exact", action="store_true", help="精确匹配")
        else:
            sub.add_argument("game", metavar="游戏ID或链接")
        sub.add_argument(
            "--via",
            choices=("auto", "web", "api"),
            default="auto",
            help="设置 BGG_TOKEN 时优先用 XML API",
        )
    for name, label in [
        ("files", "按游戏、页码和类型查附件"),
        ("rules", "筛选规则书和手册候选"),
        ("components", "查看社区列出的组件与材质"),
        ("images", "查图库、下载原尺寸图片、分类归档和浏览离线图册"),
    ]:
        sub = cmd(name, label)
        sub.add_argument("game", metavar="游戏ID或链接")
        if name == "images":
            scope = sub.add_mutually_exclusive_group()
            scope.add_argument("--page", type=positive, help="查看 BGG 图库指定页，默认仅游戏概览")
            scope.add_argument("--all", action="store_true", help="遍历图库全部页面")
            scope.add_argument("--image", metavar="图片ID或详情链接", help="按编号直接下载单张原图")
            scope.add_argument("--progress", action="store_true", help="离线核对上次批量清单和待补编号")
            scope.add_argument("--resume", action="store_true", help="沿用上次批量清单，只补缺失的原图")
            scope.add_argument(
                "--review",
                nargs="?",
                const="all",
                choices=["all", *gallery.CATEGORIES],
                help="生成本地缩略图对照表，可选分类",
            )
            scope.add_argument("--local", action="store_true", help="离线校验并更新图册和清单")
            scope.add_argument(
                "--categorize",
                nargs=2,
                metavar=("图片ID", "类别"),
                help="多个编号用逗号隔开，可选 " + "、".join(gallery.CATEGORIES),
            )
            sub.add_argument(
                "--download", action="store_true", help="下载选中原图，自动跳过已核验的图片"
            )
            sub.add_argument("--match", help="只选标题包含关键词的图片")
            sub.add_argument("--limit", type=positive, help="只选过滤后的前 N 张")
        if name in ("files", "rules"):
            sub.add_argument("--page", type=positive, default=1, help="起始页码")
            sub.add_argument(
                "--pages", type=positive, default=1, choices=range(1, 6), help="顺序查询 1–5 页，默认 1"
            )
            sub.add_argument("--lang", help="按网页语言筛选，如 English 或 en")
            sub.add_argument("--match", help="标题包含的关键词")
            if name == "files":
                sub.add_argument("--kind", choices=library.KINDS, help="按标题初筛")
    sub = cmd("file", "核对文件页的游戏、版本、语言、附件序号")
    sub.add_argument("file", metavar="文件页ID或链接")
    sub = cmd("get", "在临时后台标签中获取 BGG 附件，校验后归档")
    sub.add_argument("file", metavar="文件页ID或链接")
    sub.add_argument("--game", type=positive, help="核对游戏编号")
    sub.add_argument("--index", type=positive, help="多附件时必填，序号从 1 开始")
    sub.add_argument("--refresh", action="store_true", help="即使本地已有此来源，也重新下载")
    sub.add_argument("--kind", choices=library.KINDS)
    for action, label in [
        ("add", "把本地文件复制到游戏资料库"),
        ("fetch", "归档出版商提供的公开 HTTPS 文件直链"),
    ]:
        sub = cmd(action, label)
        sub.add_argument("game", type=positive, metavar="游戏ID")
        sub.add_argument("source", metavar="文件路径" if action == "add" else "HTTPS直链")
        sub.add_argument("--kind", choices=library.KINDS)
        sub.add_argument("--edition", help="记录版本或版本说明")
        if action == "add":
            sub.add_argument("--from-page", help="手工标注原始 BGG 文件页 ID 或链接")
    for action, label in [("list", "列出本地资料及来源"), ("find", "从归档 PDF 或文本中按页检索")]:
        sub = cmd(action, label)
        sub.add_argument("game", type=positive, metavar="游戏ID")
        sub.add_argument("--kind", choices=library.KINDS)
        if action == "find":
            sub.add_argument("query", metavar="检索词")
            sub.add_argument("--limit", type=positive, default=10)
            sub.add_argument("--ocr", action="store_true", help="本机识别无文字层的 PDF 页或 PNG、JPEG")
            sub.add_argument("--source", help="限定到 bgg list 显示的文件指纹前缀")
    sub = cmd("check-cards", "检查 CSV 或 TSV 的缺号、重号、越界与异常行")
    sub.add_argument("path", type=Path, metavar="牌表")
    sub.add_argument("--column", default="牌号", help="编号列表头，默认「牌号」")
    sub.add_argument("--range", type=int, nargs=2, required=True, metavar=("首号", "末号"))
    return p


def get(args):
    file_id, url = reference(args.file, "file")
    if not args.refresh:
        cached = []
        for record in home().glob(f"games/{args.game or '*'}/*/source.json"):
            item = json.loads(record.read_text("utf-8"))
            for src in item["sources"]:
                if (
                    src.get("file_id") == file_id
                    and src.get("index") == (args.index or 1)
                    and src["type"] == "bgg"
                    and (args.index or src.get("count", 1) == 1)
                ):
                    path = record.parent / item["name"]
                    if path.is_file() and library.checksum(path) == item["sha256"]:
                        cached.append(dict(item, path=str(path), cached=True, via="cache"))
        if len(cached) == 1 and (not args.kind or args.kind == cached[0]["kind"]):
            return cached[0]
    with TemporaryDirectory() as tmp:
        target = Path(tmp) / "attachment"
        info = browser("get", url, index=args.index, game=args.game, target=target)
        selected = info["attachment"]
        source = dict(
            type="bgg",
            file_id=file_id,
            url=info["url"],
            title=info["title"],
            index=selected["index"],
            count=len(info["attachments"]),
            date=selected["date"],
            language=info["language"],
        )
        saved = library.archive(info["game_id"], Path(info["path"]), selected["name"], source, args.kind)
        return dict(saved, cached=False, via="chrome-extension")


def resource(args):
    if args.cmd == "add":
        path = Path(args.source).expanduser().resolve()
        origin = {"type": "local", "name": path.name}
        if args.from_page:
            origin["url"] = reference(args.from_page, "file")[1]
        if args.edition:
            origin["edition"] = args.edition
        return library.archive(args.game, path, path.name, origin, args.kind)
    from .direct import download

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "attachment"
        info = download(args.source, path)
        origin = {"type": "direct", "url": info["url"]}
        if args.edition:
            origin["edition"] = args.edition
        return dict(
            library.archive(args.game, path, info["name"], origin, args.kind), cached=False, via="https"
        )


def execute(args):
    action = args.cmd
    if action == "version":
        return {"version": setup.version()}
    if action == "setup":
        return setup.install(args.component)
    if action in ("status", "login", "logout"):
        status = browser(action)
        if status["session"] not in ("disconnected", "unavailable") and not supports_background(status):
            status["hint"] = RELOAD_EXTENSION
        return {**status, "api_token_configured": api.token_configured(), "home": str(home())}
    if action == "search":
        query = args.query.strip()
        if not query:
            raise ValueError("请输入游戏名。")
        if args.via == "api" or (args.via == "auto" and api.token_configured()):
            data = api.search(query, args.exact)
            via = "xmlapi2"
        else:
            url = (
                SITE
                + "/geeksearch.php?"
                + urlencode(dict(action="search", objecttype="boardgame", q=query), quote_via=quote)
            )
            data = browser("search", url)
            if args.exact:
                data = [x for x in data if x["name"].casefold() == query.casefold()]
            via = "webkit"
        return {"source": "BoardGameGeek", "via": via, "items": data}
    if action == "check-cards":
        return cards.audit(args.path, args.column, *args.range)
    if action == "file":
        return browser("file", reference(args.file, "file")[1])
    if action == "get":
        return get(args)
    if action in ("add", "fetch"):
        return resource(args)
    if action == "find":
        return library.find(
            args.game, args.query, args.kind, min(args.limit, 500), args.source, args.ocr
        )
    if action == "list":
        return {
            "items": [x for x in library.entries(args.game) if not args.kind or x["kind"] == args.kind]
        }
    game_id, game_url = reference(args.game, "game")
    if action == "images":
        return images.select(game_id, game_url, args)
    if action == "game" and (args.via == "api" or (args.via == "auto" and api.token_configured())):
        return {"source": "BoardGameGeek", "via": "xmlapi2", **api.game(game_id)}
    if action in ("files", "rules"):
        url = f"{SITE}/files/thing/{game_id}?page={args.page}"
        found = {}
        with public.Reader() as reader:
            for page in range(args.page, args.page + args.pages):
                result = browser("files", f"{SITE}/files/thing/{game_id}?page={page}", reader=reader)
                for item in result["items"]:
                    found.setdefault(item["id"], dict(item, page=page))
                if not result["next"]:
                    break
        kind = "rules" if action == "rules" else args.kind
        lang = (args.lang or "").casefold()
        lang = {"en": "english", "zh": "chinese", "de": "german", "fr": "french", "ja": "japanese"}.get(
            lang, lang
        )
        items = []
        for item in found.values():
            item["kind"] = library.classify(item["title"])
            if kind and item["kind"] != kind:
                continue
            if lang and lang not in item["language"].casefold():
                continue
            if args.match and args.match.casefold() not in item["title"].casefold():
                continue
            items.append(item)
        return {
            "source": "BoardGameGeek",
            "via": "webkit",
            "url": url,
            "items": items,
            "next": result["next"],
            "page": page,
        }
    return {"source": "BoardGameGeek", "via": "webkit", **browser(action, game_url)}


def render(cmd, data):
    if cmd == "version":
        print("bgg", data["version"])
    elif cmd == "setup":
        if "extension" in data:
            print("已注册 Chrome 本机通信。请在 chrome://extensions 加载以下目录，随后运行 bgg status。")
            print(data["extension"])
        else:
            print("已安装 bgg-research。请在新的 Codex 对话中使用 $bgg-research。")
            print(data["skill"])
    elif "session" in data:
        labels = {
            "signed_in": "已登录",
            "guest": "请在 Chrome 中登录 https://boardgamegeek.com/login 再重试",
            "unavailable": f"扩展未连接 · 公开查询可用 · 扩展目录 {data.get('extension', '')}",
            "verification_required": "未能确认登录，可能需要人工验证。请在 Chrome 中核对站点提示。",
            "disconnected": "CLI 已断开，Chrome 保持原状",
        }
        if "extension_version" in data:
            mode = " · 临时后台标签" if supports_background(data) else ""
            print(f"扩展 {data['extension_version']}{mode}")
        status = labels.get(data["session"], "")
        if "hint" in data:
            status = " · ".join(filter(None, (status, data["hint"])))
        token = "已设置（未验证）" if data["api_token_configured"] else "未设置（可选）"
        print(f"Chrome · {status}    XML API · {token}\n资料库  {data['home']}")
    elif cmd == "images" and data.get("scope") == "progress":
        print(
            f"上次选图 {data['selected']} 张 · 已校验 {data['verified']} · "
            f"已复核分类 {data['reviewed']} · 待补 {len(data['missing'])}"
        )
        print(data["plan"])
    elif cmd == "images" and data.get("scope") == "review":
        print(f"共 {data['count']} 张 · {len(data['pages'])} 页")
        for path in data["pages"]:
            print(path)
    elif cmd == "images" and "index" in data:
        if "selected" in data:
            print(
                f"选中 {data['selected']} 张 · 新下载 {data['downloaded']} · 本地命中 {data['cached']}"
                f" · 失败 {len(data['failed'])} · 尚未尝试 {data['remaining']}"
            )
            for item in data["failed"]:
                print(f"#{item['id']}  {item['reason']}  {item['url']}")
        if data.get("image"):
            item = data["image"]
            print(
                f"#{item['id']} · {gallery.CATEGORIES[item['category']]} · "
                f"{item['width']} × {item['height']}\n{item['path']}"
            )
        if data.get("invalid"):
            print("本地文件缺失或已变化", *data["invalid"])
        print(
            f"本地图册 {data['count']} 条 · 去重后 {data['unique_count']} 张 · 已复核 {data['reviewed']} 条\n"
            + "  ".join(
                f"{gallery.CATEGORIES[key]} {count}" for key, count in data["counts"].items() if count
            )
        )
        print(data["index"], data["manifest"], sep="\n")
    elif cmd in ("get", "fetch", "add"):
        state = (
            "命中本地缓存" if data.get("cached") else "已有相同文件" if data["duplicate"] else "已归档"
        )
        if data.get("via") == "chrome-extension":
            state = f"Chrome 已联网下载 · {state}"
        print(f"{state} · {data['kind']} · {data['size']:,} 字节\n{data['path']}")
    elif cmd == "file":
        print(f"{data['game']}  #{data['game_id']}  ·  {data['title']}  ·  {data['language']}")
        for x in data["attachments"]:
            print(f"{x['index']:>2}  {x['name']}  {x['date']}  {x['details']}")
    elif cmd == "find":
        for x in data["hits"]:
            label = "〔OCR 待核〕" if x["ocr"] else ""
            print(f"{x['name']}  第 {x['page']} 页{label}  {x['snippet']}")
        if data["truncated"]:
            print("已省略部分命中，调整 --limit 或用 --source 限定版本。")
        if not data["hits"]:
            print("可检索文本中没有命中。")
        for x in data["skipped"]:
            print(f"未检索  {x['name']}  {x['reason']}")
    elif cmd == "check-cards":
        print(f"{data['rows']} 行  " + ("编号完整且唯一" if data["ok"] else "发现异常"))
        for field, label in [
            ("missing", "缺号"),
            ("duplicates", "重号"),
            ("unexpected", "范围外"),
            ("invalid_rows", "异常行"),
        ]:
            if data[field]:
                print(label, *data[field])
    elif cmd in ("search", "rules", "files", "list"):
        for x in data["items"]:
            if cmd == "list":
                print(f"{x['kind']:7}  {x['name']}  {x['sha256'][:12]}\n         {x['path']}")
                for origin in x["sources"]:
                    print(
                        "        ",
                        origin.get("edition") or origin.get("title", ""),
                        origin.get("url") or "本地文件",
                    )
            elif cmd == "search":
                print(f"{x['id']:>7}  {x['year'] or '—'}  {x['name']}  {x['url']}")
            else:
                print(f"{x['id']:>7}  {x['kind']:7}  {x['language']:<12}  {x['title']}")
        if not data["items"]:
            print("本页无匹配资料。" if cmd in ("files", "rules") else "无匹配结果。")
        if data.get("next"):
            print(f"下一页  --page {data['page'] + 1}")
    else:
        print(f"{data['name']}  #{data['id']}  {data['url']}")
        if cmd == "components":
            print("\n".join(data["components"]) or "游戏页未列出可识别的组件，请核对规则书。")
        elif cmd == "images":
            for ref in data["images"]:
                print(ref["title"], ref["url"])
            print("图库", data["gallery"])
            if "total" in data:
                print(f"本次列出 {len(data['images'])} 张 · 图库共 {data['total']} 张")
            if data.get("next"):
                print(f"下一页  --page {data['next']}")
        else:
            for key, label in [
                ("year", "年份"),
                ("players", "人数"),
                ("playtime", "分钟"),
                ("mechanics", "机制"),
                ("categories", "分类"),
                ("designers", "设计"),
                ("publishers", "出版"),
            ]:
                value = data.get(key)
                if isinstance(value, list):
                    value = "、".join(value)
                if isinstance(value, dict):
                    value = "–".join(dict.fromkeys(str(value[k]) for k in ("min", "max") if value[k]))
                print(label, value or "—")
    if "source" in data:
        print("来源", data["source"])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    if as_json:
        argv.remove("--json")
    p = parser()
    args = p.parse_args(argv)
    if args.version:
        if args.cmd:
            p.error("--version 不能与其他命令一起使用。")
        args.cmd = "version"
    elif not args.cmd:
        p.error("请选择命令，运行 bgg --help 查看帮助。")
    args.json = as_json
    try:
        data = execute(args)
        if as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            render(args.cmd, data)
        if args.cmd in ("status", "login") and data.get("session") not in ("signed_in", "disconnected"):
            return 6
        if data.get("ok") is False:
            return 5 if args.cmd == "images" else 3
        if args.cmd == "find" and len(data["skipped"]) == data["files"]:
            return 4
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(
            json.dumps({"error": str(exc)}, ensure_ascii=False) if as_json else f"未完成 · {exc}",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        print("操作已取消。", file=sys.stderr)
        return 130
