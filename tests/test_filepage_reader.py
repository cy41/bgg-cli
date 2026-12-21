"""在无窗口 WebKit 中复核扩展临时文件页的只读脚本。"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_file_dom import _DETAIL, _HARNESS, _ROOT, _detail, _version

_DATE = "2017年11月12日"
_SITE = "https://boardgamegeek.com"
_FIRST = "/file/download_redirect/200467/rules.pdf?ticket=fixture%2B4&v=1"
_SECOND = "/file/download_redirect/304697"
_CSP = """<meta http-equiv="Content-Security-Policy"
content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">"""


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "需要 macOS WebKit 和 Swift")
class FilePageReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        harness = root / "fixture.swift"
        harness.write_text(_HARNESS, encoding="utf-8")
        cls.runner = root / "fixture"
        subprocess.run(
            ["swiftc", str(harness), "-o", str(cls.runner)], capture_output=True, check=True, timeout=30
        )
        reader = (_ROOT / "chrome/filepage.js").read_text(encoding="utf-8")
        cls.script = root / "read.js"
        # 原样执行扩展文件。只在模拟用户接管时改变测试文档的可见性或焦点。
        cls.script.write_text(
            """(target, action) => {
              if (action === 'visible') Object.defineProperty(document, 'hidden', {value:false});
              if (action === 'focused') Object.defineProperty(document, 'hasFocus', {value:()=>true});
              const before = document.documentElement.outerHTML;
              const read = () => (
            """
            + reader
            + """
              );
              const first = read();
              if (JSON.stringify(first) !== JSON.stringify(read()) ||
                  document.documentElement.outerHTML !== before) throw Error('读取文件页改变了页面状态');
              return first;
            }""",
            encoding="utf-8",
        )

    def read(self, markup, current=_DETAIL, action="background"):
        fixture = dict(
            html="<!doctype html><html><head>" + _CSP + "</head><body>" + markup + "</body></html>",
            current=current,
            target=_DETAIL,
            action=action,
        )
        result = subprocess.run(
            [self.runner, self.script],
            input=json.dumps(fixture),
            capture_output=True,
            text=True,
            timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def test_signed_links_keep_parameters_format_and_unavailable_versions(self):
        markup = _detail(
            _version("旧版", "PDF", _DATE),
            _version("mfg3511_rules_v2_0", "PDF", _DATE, _FIRST),
            _version("补充规则.ZIP", "ZIP", _DATE, _SECOND),
        )
        expected = {
            "file_id": 155409,
            "game": 182874,
            "versions": [
                None,
                {"filename": "mfg3511_rules_v2_0.pdf", "link": _SITE + _FIRST},
                {"filename": "补充规则.ZIP", "link": _SITE + _SECOND},
            ],
        }
        self.assertEqual(self.read(markup), expected)
        self.assertEqual(self.read(markup, _SITE + "/filepage/155409"), expected)

    def test_unready_and_invalid_links_do_not_produce_an_attachment(self):
        self.assertIsNone(self.read("<header><button>Sign In</button></header>" + _detail()))
        links = [
            "https://example.invalid/file/download_redirect/86",
            "https://boardgamegeek.com.example.invalid/file/download_redirect/86",
            "http://boardgamegeek.com/file/download_redirect/86",
            "https://user:fixture@boardgamegeek.com/file/download_redirect/86",
            "/file/download_redirect/86#fragment",
            "/filepage/869432",
            "/geeksearch.php?next=/file/download_redirect/86",
            "javascript:void(0)",
        ]
        hidden = _version("hidden", "PDF", _DATE, _FIRST).replace(
            "<a href=", '<a style="display:none" href='
        )
        double = _version("rules", "PDF", _DATE, _FIRST).replace(
            "</h2>", f'<a href="{_SECOND}">Second</a></h2>'
        )
        markup = _detail(hidden, double, *(_version("rules", "PDF", _DATE, link) for link in links))
        markup += '<footer><a href="/file/download_redirect/97">Unrelated download</a></footer>'
        self.assertEqual(self.read(markup)["versions"], [None] * (len(links) + 2))

    def test_visible_or_focused_page_belongs_to_user(self):
        markup = _detail(_version("rules", "PDF", _DATE, _FIRST))
        for action in ("visible", "focused"):
            with self.subTest(action=action):
                self.assertEqual(self.read(markup, action=action), {"error": "TAB_TAKEN"})

    def test_origin_and_file_page_are_checked_before_extracting(self):
        markup = _detail(_version("rules", "PDF", _DATE, _FIRST))
        for current in (
            _SITE + "/boardgame/182874/grand-austria-hotel",
            _SITE + "/filepage/0/invalid",
            _DETAIL + "/extra",
            "http://boardgamegeek.com/filepage/155409",
            "https://boardgamegeek.com.example.invalid/filepage/155409",
        ):
            with self.subTest(current=current):
                self.assertEqual(self.read(markup, current), {"error": "MISMATCH"})

    def test_guest_challenge_and_limit_are_distinct(self):
        markup = _detail(_version("rules", "PDF", _DATE))
        guest = "<header><button>Sign In</button></header>" + markup
        limited = markup.replace(
            "<gg-file ", '<p role="alert">You have reached the daily download limit.</p><gg-file '
        )
        self.assertEqual(self.read(guest), {"error": "SIGN_IN"})
        self.assertEqual(self.read('<form id="challenge-form"></form>'), {"error": "LINK_VERIFY"})
        self.assertEqual(self.read(limited), {"error": "DOWNLOAD_LIMIT"})
