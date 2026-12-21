"""bgg 命令行入口。"""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode

from . import api, auth, cards, gallery, images, library, native, public, setup
from .arguments import Parser, globals_and_command
from .i18n import preference, set_locale, tr, using
from .web import SITE, ActionRequired, browser, home, positive, reference, supports_background


def parser():
    p = Parser(
        prog="bgg",
        description=tr(
            "Look up board games, archive files and search rulebooks by page. All commands support --json.",
            "查桌游、归档附件、按页查规则。所有命令均可加 --json。",
        ),
    )
    p.add_argument(
        "--locale",
        metavar="{en,zh}",
        help=tr(
            "Override the CLI language before or after a command",
            "仅本次使用指定的界面语言，可放在子命令前后",
        ),
    )
    p.add_argument(
        "--json",
        action="store_true",
        help=tr("Print JSON (also valid after the command)", "输出 JSON，也适用于子命令后"),
    )
    p.add_argument(
        "--version", action="store_true", help=tr("Show the installed version", "显示当前安装版本")
    )
    commands = p.add_subparsers(prog=p.prog, dest="cmd", metavar=tr("COMMAND", "命令"))

    def cmd(name, help_text):
        return commands.add_parser(name, help=help_text, description=help_text)

    sub = cmd("language", tr("Show or save the CLI language", "查看或保存界面语言"))
    sub.add_argument(
        "value",
        nargs="?",
        choices=("en", "zh", "zh-CN", "reset"),
        help=tr(
            "Save English or Chinese, or reset to English. BGG_LOCALE overrides the saved preference.",
            "保存英文或中文偏好，reset 恢复默认英文。BGG_LOCALE 优先于已保存的偏好。",
        ),
    )
    sub = cmd(
        "setup",
        tr(
            "Register the Chrome native host or install the bgg-research Skill",
            "注册 Chrome 本机通信或安装 bgg-research Skill",
        ),
    )
    components = sub.add_subparsers(dest="component", required=True, metavar="{chrome,skill}")
    components.add_parser("chrome", help=tr("Register the Chrome native host", "注册 Chrome 本机通信"))
    skills = components.add_parser(
        "skill",
        help=tr("Link the Skill for local AI assistants", "为本机 AI 助手链接 Skill"),
        description=tr(
            "Choose one or more assistants. Example: bgg setup skill claude gemini",
            "可选择一个或多个助手。例如 bgg setup skill claude gemini",
        ),
    )
    skills.add_argument(
        "agents",
        nargs="*",
        metavar=tr("AGENT", "助手"),
        help=tr("Default: codex. Choices: ", "默认 codex。可选 ") + ", ".join(setup.AGENTS),
    )
    modes = skills.add_mutually_exclusive_group()
    modes.add_argument(
        "--list",
        action="store_true",
        dest="list_only",
        help=tr("Check Skill paths without writing files", "只查看 Skill 路径和状态，不写入文件"),
    )
    modes.add_argument(
        "--all",
        action="store_true",
        dest="all_agents",
        help=tr("Install for every supported assistant", "为所有支持的助手安装"),
    )

    def wait_option(sub):
        sub.add_argument(
            "--wait",
            type=int,
            metavar=tr("SECONDS", "秒"),
            help=tr(
                "Wait for Chrome or sign-in (180 seconds in a terminal, 0 for a single check)",
                "等待连接或登录的秒数。交互终端默认 180 秒，0 只检查一次",
            ),
        )

    sub = cmd(
        "login",
        tr(
            "Set up the Chrome connection and verify the BGG session",
            "自动配置 Chrome 连接并核验 BGG 登录",
        ),
    )
    wait_option(sub)
    sub = cmd(
        "keepalive",
        tr(
            "Show or change background session checks for this Mac user",
            "查看或切换当前 Mac 用户的后台登录续期",
        ),
    )
    sub.add_argument(
        "value",
        nargs="?",
        choices=("on", "off"),
        help=tr(
            "Use the connected Chrome extension every two hours",
            "每两小时使用已连接的 Chrome 扩展检查一次",
        ),
    )
    cmd(
        "status",
        tr("Check the Chrome session and XML API settings", "检查 Chrome 中的 BGG 登录和 XML API 配置"),
    )
    cmd(
        "logout",
        tr(
            "Disconnect the CLI and keep your BGG session in Chrome",
            "断开 CLI 对 Chrome 的访问，保留浏览器里的登录",
        ),
    )
    game_ref = tr("GAME_ID_OR_URL", "游戏ID或链接")
    file_ref = tr("FILE_PAGE_ID_OR_URL", "文件页ID或链接")
    for action, help_text in [
        ("search", tr("Find games and expansions by name", "按名称搜索桌游及扩展")),
        ("game", tr("Look up game details and mechanisms", "查游戏资料和机制")),
    ]:
        sub = cmd(action, help_text)
        if action == "search":
            sub.add_argument("query", metavar=tr("GAME_NAME", "游戏名"))
            sub.add_argument(
                "--exact", action="store_true", help=tr("Match the exact title", "精确匹配")
            )
        else:
            sub.add_argument("game", metavar=game_ref)
        sub.add_argument(
            "--via",
            choices=("auto", "web", "api"),
            default="auto",
            help=tr("Prefer the XML API when BGG_TOKEN is set", "设置 BGG_TOKEN 时优先用 XML API"),
        )
    for name, label in [
        ("files", tr("Find files by game, page and type", "按游戏、页码和类型查附件")),
        ("rules", tr("Find rulebooks and manuals", "筛选规则书和手册候选")),
        (
            "components",
            tr("View community lists of components and materials", "查看社区列出的组件与材质"),
        ),
        (
            "images",
            tr(
                "Browse, download and organize original images",
                "查图库、下载原尺寸图片、分类归档和浏览离线图册",
            ),
        ),
    ]:
        sub = cmd(name, label)
        sub.add_argument("game", metavar=game_ref)
        if name == "images":
            scope = sub.add_mutually_exclusive_group()
            scope.add_argument(
                "--page",
                metavar=tr("PAGE", "页码"),
                type=positive,
                help=tr(
                    "Show a gallery page (defaults to the game overview)",
                    "查看 BGG 图库指定页，默认仅游戏概览",
                ),
            )
            scope.add_argument(
                "--all", action="store_true", help=tr("Read all gallery pages", "遍历图库全部页面")
            )
            scope.add_argument(
                "--image",
                metavar=tr("IMAGE_ID_OR_URL", "图片ID或详情链接"),
                help=tr("Download one original image", "按编号直接下载单张原图"),
            )
            scope.add_argument(
                "--progress",
                action="store_true",
                help=tr(
                    "Check the last batch for missing images offline", "离线核对上次批量清单和待补编号"
                ),
            )
            scope.add_argument(
                "--resume",
                action="store_true",
                help=tr(
                    "Download only missing images from the last batch",
                    "沿用上次批量清单，只补缺失的原图",
                ),
            )
            scope.add_argument(
                "--review",
                metavar=tr("CATEGORY", "类别"),
                nargs="?",
                const="all",
                choices=["all", *gallery.CATEGORIES],
                help=tr(
                    "Make contact sheets for one category or all images",
                    "生成本地缩略图对照表，默认全部分类",
                ),
            )
            scope.add_argument(
                "--local",
                action="store_true",
                help=tr(
                    "Verify and rebuild the offline gallery and manifest", "离线校验并更新图册和清单"
                ),
            )
            scope.add_argument(
                "--categorize",
                nargs=2,
                metavar=(tr("IMAGE_IDS", "图片ID"), tr("CATEGORY", "类别")),
                help=tr(
                    "Set a category for comma-separated IDs. Choose from ", "多个编号用逗号隔开，可选 "
                )
                + ", ".join(gallery.CATEGORIES),
            )
            sub.add_argument(
                "--download",
                action="store_true",
                help=tr(
                    "Download selected originals and skip verified files",
                    "下载选中原图，自动跳过已核验的图片",
                ),
            )
            sub.add_argument(
                "--match",
                metavar=tr("TEXT", "关键词"),
                help=tr("Keep images whose titles contain this text", "只选标题包含关键词的图片"),
            )
            sub.add_argument(
                "--limit",
                metavar=tr("N", "数量"),
                type=positive,
                help=tr("Keep the first N matches", "只选过滤后的前 N 张"),
            )
        if name in ("files", "rules"):
            sub.add_argument(
                "--page",
                metavar=tr("PAGE", "页码"),
                type=positive,
                default=1,
                help=tr("First page to read", "起始页码"),
            )
            sub.add_argument(
                "--pages",
                type=positive,
                default=1,
                choices=range(1, 6),
                help=tr("Read 1–5 consecutive pages (default 1)", "顺序查询 1–5 页，默认 1"),
            )
            sub.add_argument(
                "--lang",
                metavar=tr("LANG", "资料语言"),
                help=tr(
                    "Filter files by language, e.g. English or en", "按资料语言筛选，如 English 或 en"
                ),
            )
            sub.add_argument(
                "--match",
                metavar=tr("TEXT", "关键词"),
                help=tr("Keep titles containing this text", "标题包含的关键词"),
            )
            if name == "files":
                sub.add_argument(
                    "--kind",
                    choices=library.KINDS,
                    help=tr("Filter by type inferred from the title", "按标题初筛"),
                )
    sub = cmd(
        "file",
        tr(
            "Check game, versions, language and attachment numbers",
            "核对文件页的游戏、版本、语言、附件序号",
        ),
    )
    sub.add_argument("file", metavar=file_ref)
    sub = cmd(
        "get",
        tr(
            "Use a background tab to download and verify a BGG file",
            "在临时后台标签中获取 BGG 附件，校验后归档",
        ),
    )
    sub.add_argument("file", metavar=file_ref)
    wait_option(sub)
    sub.add_argument(
        "--game",
        metavar=tr("GAME_ID", "游戏ID"),
        type=positive,
        help=tr("Verify the game ID", "核对游戏编号"),
    )
    sub.add_argument(
        "--index",
        metavar=tr("INDEX", "序号"),
        type=positive,
        help=tr(
            "Attachment number starting at 1, required for multiple files", "多附件时必填，序号从 1 开始"
        ),
    )
    sub.add_argument(
        "--refresh",
        action="store_true",
        help=tr("Download again even if a copy is cached", "即使本地已有此来源，也重新下载"),
    )
    kind_help = tr("File type for the archive", "指定归档类型")
    sub.add_argument("--kind", choices=library.KINDS, help=kind_help)
    for action, label in [
        ("add", tr("Copy a local file into the game library", "把本地文件复制到游戏资料库")),
        (
            "fetch",
            tr("Archive a public file from a direct HTTPS link", "归档出版商提供的公开 HTTPS 文件直链"),
        ),
    ]:
        sub = cmd(action, label)
        sub.add_argument("game", type=positive, metavar=tr("GAME_ID", "游戏ID"))
        sub.add_argument(
            "source", metavar=tr("PATH", "文件路径") if action == "add" else tr("HTTPS_URL", "HTTPS直链")
        )
        sub.add_argument("--kind", choices=library.KINDS, help=kind_help)
        sub.add_argument(
            "--edition",
            metavar=tr("EDITION", "版本"),
            help=tr("Record the edition or version notes", "记录版本或版本说明"),
        )
        if action == "add":
            sub.add_argument(
                "--from-page",
                metavar=file_ref,
                help=tr(
                    "Record the original BGG file page ID or URL", "手工标注原始 BGG 文件页 ID 或链接"
                ),
            )
    for action, label in [
        ("list", tr("List local files and their sources", "列出本地资料及来源")),
        ("find", tr("Search archived PDFs and text by page", "从归档 PDF 或文本中按页检索")),
    ]:
        sub = cmd(action, label)
        sub.add_argument("game", type=positive, metavar=tr("GAME_ID", "游戏ID"))
        sub.add_argument(
            "--kind", choices=library.KINDS, help=tr("Filter by file type", "按归档类型筛选")
        )
        if action == "find":
            sub.add_argument("query", metavar=tr("QUERY", "检索词"))
            sub.add_argument(
                "--limit",
                metavar=tr("N", "数量"),
                type=positive,
                default=10,
                help=tr("Maximum hits to show (default 10)", "最多显示的匹配数，默认 10"),
            )
            sub.add_argument(
                "--ocr",
                action="store_true",
                help=tr(
                    "Use local OCR for scanned PDF pages, PNGs and JPEGs",
                    "本机识别无文字层的 PDF 页或 PNG、JPEG",
                ),
            )
            sub.add_argument(
                "--source",
                metavar=tr("PREFIX", "指纹前缀"),
                help=tr("Match a SHA-256 prefix from bgg list", "限定到 bgg list 显示的文件指纹前缀"),
            )
    sub = cmd(
        "check-cards",
        tr(
            "Check a CSV or TSV for numbering errors and malformed rows",
            "检查 CSV 或 TSV 的缺号、重号、越界与异常行",
        ),
    )
    sub.add_argument("path", type=Path, metavar=tr("CARD_LIST", "牌表"))
    sub.add_argument(
        "--column",
        metavar=tr("NAME", "列名"),
        help=tr(
            "Card number column (auto-detects id and the Chinese card number header)",
            "编号列表头，默认先找「牌号」，再找 id",
        ),
    )
    sub.add_argument(
        "--range",
        type=int,
        nargs=2,
        required=True,
        metavar=(tr("FIRST", "首号"), tr("LAST", "末号")),
        help=tr("Expected range, including both endpoints", "预期编号范围，包含首尾"),
    )
    return p


def _connect(args):
    wait = args.wait
    if wait is None and not args.json and sys.stdin.isatty() and sys.stderr.isatty():
        wait = auth.INTERACTIVE_WAIT

    def notify(hint):
        print(hint, file=sys.stderr, flush=True)
        print(
            tr(
                "Waiting for Chrome. This command will continue automatically.",
                "正在等待 Chrome，完成后本命令会自动继续。",
            ),
            file=sys.stderr,
            flush=True,
        )

    return auth.connect(wait, None if args.json else notify)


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
        info = browser(
            "get", url, index=args.index, game=args.game, target=target, connect=lambda: _connect(args)
        )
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
    if action == "keepalive":
        return native.maintenance(args.value)
    if action == "language":
        if args.value is not None:
            set_locale(home(), args.value)
        return preference(home(), args.locale)
    if action == "version":
        return {"version": setup.version()}
    if action == "setup":
        if args.component == "chrome":
            return setup.install("chrome")
        return setup.install(
            "skill", agents=args.agents, list_only=args.list_only, all_agents=args.all_agents
        )
    if action in ("status", "login", "logout"):
        if action == "login":
            status = browser(action, connect=lambda: _connect(args))
        else:
            status = browser(action)
            if action == "status":
                status = auth.describe(status)
        return {**status, "api_token_configured": api.token_configured(), "home": str(home())}
    if action == "search":
        query = args.query.strip()
        if not query:
            raise ValueError(tr("Enter a game name.", "请输入游戏名。"))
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
    elif cmd == "keepalive":
        labels = {
            "off": tr("Off", "已关闭"),
            "waiting": tr(
                "On · Waiting for a compatible Chrome connection", "已开启 · 等待兼容的 Chrome 连接"
            ),
            "scheduled": tr("On · First check scheduled", "已开启 · 等待首次检查"),
            "active": tr("On · Every 2 hours while idle", "已开启 · 空闲时每 2 小时检查一次"),
            "paused": tr("Paused · Check bgg status", "已暂停 · 请用 bgg status 核对"),
            "deferred": tr("On · Network check deferred", "已开启 · 网络检查已推迟"),
        }
        print(tr("BGG session checks", "BGG 后台续期"), labels[data["state"]], sep=" · ")
    elif cmd == "language":
        sources = {
            "flag": "--locale",
            "environment": "BGG_LOCALE",
            "saved": tr("saved preference", "已保存的偏好"),
            "default": tr("default", "默认"),
        }
        names = {"en": "English (en)", "zh": tr("Simplified Chinese (zh)", "简体中文 (zh)")}
        source = data["source"]
        print(tr("CLI language", "界面语言"), names[data["locale"]], "·", sources[source])
        if source in ("flag", "environment") and data["saved"] != data["locale"]:
            saved = names[data["saved"]] if data["saved"] else tr("English (default)", "英文（默认）")
            print(tr("Without overrides", "未临时指定语言时"), saved)
    elif cmd == "setup":
        if "extension" in data:
            print(
                tr(
                    "Chrome native host registered. Load this folder at chrome://extensions, then run bgg status.",
                    "已注册 Chrome 本机通信。请在 chrome://extensions 加载以下目录，随后运行 bgg status。",
                )
            )
            print(data["extension"])
        elif "skills" in data:
            labels = {
                "installed": tr("installed", "已安装"),
                "missing": tr("not installed", "未安装"),
                "conflict": tr("path in use", "路径已被占用"),
            }
            for entry in data["skills"]:
                print(setup.AGENTS[entry["agent"]][0], "·", labels[entry["status"]], "·", entry["path"])
        else:
            print(
                tr(
                    "Installed bgg-research. Use $bgg-research in a new Codex chat.",
                    "已安装 bgg-research。请在新的 Codex 对话中使用 $bgg-research。",
                )
            )
            print(data["skill"])
    elif "session" in data:
        if data["session"] == "disconnected":
            status = tr("CLI disconnected · Chrome session unchanged", "CLI 已断开，Chrome 保持原状")
            if cmd == "status" and data.get("hint"):
                status += " · " + data["hint"]
        else:
            status = data.get("hint") or tr("Signed in", "已登录")
        if cmd == "login":
            print(f"Chrome · {status}")
            return
        if "extension_version" in data:
            mode = (
                tr(" · Temporary background tab", " · 临时后台标签") if supports_background(data) else ""
            )
            print(f"{tr('Extension', '扩展')} {data['extension_version']}{mode}")
        token = (
            tr("Configured (unverified)", "已设置（未验证）")
            if data["api_token_configured"]
            else tr("Not set (optional)", "未设置（可选）")
        )
        print(f"Chrome · {status}    XML API · {token}")
        print(tr("Library", "资料库"), data["home"], sep="  ")
    elif cmd == "images" and data.get("scope") == "progress":
        print(
            tr(
                "Last selection {selected} · Verified {verified} · Reviewed {reviewed} · Missing {missing}",
                "上次选图 {selected} 张 · 已校验 {verified} · 已复核分类 {reviewed} · 待补 {missing}",
            ).format(
                selected=data["selected"],
                verified=data["verified"],
                reviewed=data["reviewed"],
                missing=len(data["missing"]),
            )
        )
        print(data["plan"])
    elif cmd == "images" and data.get("scope") == "review":
        print(tr("Images {} · Pages {}", "共 {} 张 · {} 页").format(data["count"], len(data["pages"])))
        for path in data["pages"]:
            print(path)
    elif cmd == "images" and "index" in data:
        # 仅翻译显示标签，资料库中的分类路径保持原样。
        def category_name(key):
            labels = {"play": "Gameplay", "aids": "Player aids", "other": "Uncategorized"}
            return tr(labels.get(key, key.capitalize()), gallery.CATEGORIES[key])

        if "selected" in data:
            print(
                tr(
                    "Selected {selected} · Downloaded {downloaded} · Cached {cached} · "
                    "Failed {errors} · Untried {remaining}",
                    "选中 {selected} 张 · 新下载 {downloaded} · 本地命中 {cached}"
                    " · 失败 {errors} · 尚未尝试 {remaining}",
                ).format(errors=len(data["failed"]), **data)
            )
            for item in data["failed"]:
                print(f"#{item['id']}  {item['reason']}  {item['url']}")
        if data.get("image"):
            item = data["image"]
            print(
                f"#{item['id']} · {category_name(item['category'])} · "
                f"{item['width']} × {item['height']}\n{item['path']}"
            )
        if data.get("invalid"):
            print(tr("Missing or modified local files", "本地文件缺失或已变化"), *data["invalid"])
        print(
            tr(
                "Local gallery · Entries {count} · Unique images {unique_count} · Reviewed {reviewed}",
                "本地图册 {count} 条 · 去重后 {unique_count} 张 · 已复核 {reviewed} 条",
            ).format(**data)
        )
        if categories := "  ".join(
            f"{category_name(key)} {count}" for key, count in data["counts"].items() if count
        ):
            print(categories)
        print(data["index"], data["manifest"], sep="\n")
    elif cmd in ("get", "fetch", "add"):
        if data.get("cached"):
            state = tr("Cache hit", "命中本地缓存")
        elif data["duplicate"]:
            state = tr("Identical file already archived", "已有相同文件")
        else:
            state = tr("Archived", "已归档")
        if data.get("via") == "chrome-extension":
            state = tr("Downloaded via Chrome", "Chrome 已联网下载") + " · " + state
        print(f"{state} · {data['kind']} · {data['size']:,} {tr('bytes', '字节')}\n{data['path']}")
    elif cmd == "file":
        print(f"{data['game']}  #{data['game_id']}  ·  {data['title']}  ·  {data['language']}")
        for x in data["attachments"]:
            print(f"{x['index']:>2}  {x['name']}  {x['date']}  {x['details']}")
    elif cmd == "find":
        for x in data["hits"]:
            label = tr(" [verify OCR]", "〔OCR 待核〕") if x["ocr"] else ""
            page = tr("Page {}", "第 {} 页").format(x["page"])
            print(f"{x['name']}  {page}{label}  {x['snippet']}")
        if data["truncated"]:
            print(
                tr(
                    "More matches available. Increase --limit or select a file with --source.",
                    "已省略部分命中，调整 --limit 或用 --source 限定版本。",
                )
            )
        if not data["hits"]:
            print(tr("No matches in searchable text.", "可检索文本中没有命中。"))
        for x in data["skipped"]:
            print(tr("Skipped", "未检索"), x["name"], x["reason"], sep="  ")
    elif cmd == "check-cards":
        status = (
            tr("All numbers present and unique", "编号完整且唯一")
            if data["ok"]
            else tr("Issues found", "发现异常")
        )
        print(tr("Rows {}", "{} 行").format(data["rows"]), status, sep="  ")
        for field, label in [
            ("missing", tr("Missing", "缺号")),
            ("duplicates", tr("Duplicates", "重号")),
            ("unexpected", tr("Out of range", "范围外")),
            ("invalid_rows", tr("Malformed rows", "异常行")),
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
                        origin.get("url") or tr("Local file", "本地文件"),
                    )
            elif cmd == "search":
                print(f"{x['id']:>7}  {x['year'] or '—'}  {x['name']}  {x['url']}")
            else:
                print(f"{x['id']:>7}  {x['kind']:7}  {x['language']:<12}  {x['title']}")
        if not data["items"]:
            print(
                tr("No matches on these pages.", "本页无匹配资料。")
                if cmd in ("files", "rules")
                else tr("No matches.", "无匹配结果。")
            )
        if data.get("next"):
            print(tr("Next page", "下一页"), f"--page {data['page'] + 1}", sep="  ")
    else:
        print(f"{data['name']}  #{data['id']}  {data['url']}")
        if cmd == "components":
            print(
                "\n".join(data["components"])
                or tr(
                    "No recognizable components on the game page. Check the rulebook.",
                    "游戏页未列出可识别的组件，请核对规则书。",
                )
            )
        elif cmd == "images":
            for ref in data["images"]:
                print(ref["title"], ref["url"])
            print(tr("Gallery", "图库"), data["gallery"])
            if "total" in data:
                print(
                    tr("Showing {} of {} images", "本次列出 {} 张 · 图库共 {} 张").format(
                        len(data["images"]), data["total"]
                    )
                )
            if data.get("next"):
                print(tr("Next page", "下一页"), f"--page {data['next']}", sep="  ")
        else:
            for key, label in [
                ("year", tr("Year", "年份")),
                ("players", tr("Players", "人数")),
                ("playtime", tr("Minutes", "分钟")),
                ("mechanics", tr("Mechanisms", "机制")),
                ("categories", tr("Categories", "分类")),
                ("designers", tr("Designers", "设计")),
                ("publishers", tr("Publishers", "出版")),
            ]:
                value = data.get(key)
                if isinstance(value, list):
                    value = tr(", ", "、").join(value)
                if isinstance(value, dict):
                    value = "–".join(dict.fromkeys(str(value[k]) for k in ("min", "max") if value[k]))
                print(label, value or "—")
    if "source" in data and cmd != "language":
        print(tr("Source", "来源"), data["source"])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    with using("en"):
        try:
            options, command = globals_and_command(argv)
            state = preference(home(), options.locale)
        except (ValueError, argparse.ArgumentError) as exc:
            parser().error(str(exc))
    with using(state["locale"]):
        return _run(command, options)


def _run(command, options):
    p = parser()
    args = p.parse_args(command)
    if args.cmd in ("get", "login") and args.wait is not None and args.wait < 0:
        p.error(tr("--wait expects zero or more seconds.", "--wait 秒数不能为负数。"))
    if args.cmd == "setup" and args.component == "skill":
        if args.agents and args.all_agents:
            p.error(tr("Use --all without assistant names.", "使用 --all 时无需指定助手名。"))
        for agent in args.agents:
            if agent not in setup.AGENTS:
                p.error(
                    tr(f"Unknown assistant {agent}. Choose from ", f"未知助手 {agent}。可选 ")
                    + ", ".join(setup.AGENTS)
                )
    if args.version:
        if args.cmd:
            p.error(tr("Use --version on its own.", "--version 不能与其他命令一起使用。"))
        args.cmd = "version"
    elif not args.cmd:
        p.error(
            tr(
                "Choose a command. Run bgg --help for the list.",
                "请选择命令，运行 bgg --help 查看帮助。",
            )
        )
    args.json = options.json
    args.locale = options.locale
    try:
        data = execute(args)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        elif args.cmd == "language":
            with using(data["locale"]):
                render(args.cmd, data)
        else:
            render(args.cmd, data)
        if args.cmd == "login" and data.get("next_action"):
            return 6
        if args.cmd in ("status", "login") and data.get("session") not in ("signed_in", "disconnected"):
            return 6
        if data.get("ok") is False:
            return 5 if args.cmd == "images" else 3
        if args.cmd == "find" and len(data["skipped"]) == data["files"]:
            return 4
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(
            json.dumps(
                {"error": str(exc), **(exc.details if isinstance(exc, ActionRequired) else {})},
                ensure_ascii=False,
            )
            if args.json
            else tr(f"Error · {exc}", f"未完成 · {exc}"),
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        print(tr("Cancelled.", "操作已取消。"), file=sys.stderr)
        return 130
