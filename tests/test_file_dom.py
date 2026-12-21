"""用无窗口 WebKit 在本地验证可见 HTML 与文件解析接口。"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bggcli import pages

_ROOT = Path(__file__).resolve().parents[1]
_LIST = "https://boardgamegeek.com/files/thing/182874?page=3"
_DETAIL = "https://boardgamegeek.com/filepage/155409/official-english-rules"
_HARNESS = """
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
guard app.activationPolicy() == .prohibited else { exit(1) }
let input = try! JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile()) as! [String: String]
let source = try! String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)
let configuration = WKWebViewConfiguration()
configuration.websiteDataStore = .nonPersistent()
let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 1200), configuration: configuration)

final class Fixture: NSObject, WKNavigationDelegate {
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    webView.callAsyncJavaScript("return (" + source + ")(target, action)",
      arguments: ["target": input["target"]!, "action": input["action"]!], in: nil, in: .defaultClient
    ) { result in
      switch result {
      case .success(let value):
        let data = try! JSONSerialization.data(withJSONObject: value ?? NSNull(), options: .fragmentsAllowed)
        print(String(decoding: data, as: UTF8.self))
        exit(0)
      case .failure(let error):
        print(error.localizedDescription)
        exit(1)
      }
    }
  }
}
let fixture = Fixture()
web.navigationDelegate = fixture
web.loadHTMLString(input["html"]!, baseURL: URL(string: input["current"]!))
app.run()
"""


def _list(page=3, game=182874):
    return f"""
    <div class="global-body-content-primary">
      <h1>Files</h1>
      <ul class="pagination-nav">
        <li class="pagination-nav__form">Results - Page {page}</li>
        <li><a href="/files/thing/{game}?page=4" aria-label="Next">Next Page</a></li>
      </ul>
      <ul>
        <li class="filepage-section"><header>
          <h2><a href="/filepage/155409/official-english-rules">Official English Rules</a></h2>
          <p class="filepage-meta">Publisher · <span class="filepage-language">English</span>
          · <span class="filepage-postdate">2017年11月12日</span></p>
        </header></li>
        <li class="filepage-section" hidden><h2><a href="/filepage/93/hidden">Hidden file</a></h2></li>
      </ul>
    </div>
    <a href="/filepage/94/footer">Unrelated link</a>
    """


def _version(name, file_format, date, href=""):
    return f"""
    <li class="timeline-item">
      <div class="timeline-time"><time>{date}</time></div>
      <section class="timeline-data">
        <gg-file style="display:block">
          <h2 class="timeline-title"><a href="{href}">{name}<span>{file_format}</span></a></h2>
          <p>1.4MB · 9.9K Downloads</p>
          <p>Official rules for this version</p>
        </gg-file>
      </section>
    </li>
    """


def _detail(*versions):
    content = "".join(versions)
    return f"""
    <a href="/boardgame/55/side-bar-game">Unrelated game</a>
    <div class="global-body-content-primary">
      <nav aria-label="Breadcrumbs"><ol>
        <li><a href="/boardgame/182874/grand-austria-hotel">Grand Austria Hotel</a></li>
        <li><a href="/boardgame/182874/grand-austria-hotel/files">Files</a></li>
      </ol></nav>
      <h1 class="caption-title">Official English Rules</h1>
      <p><span>Language:</span> <span>English</span></p>
      <ol class="timeline">{content}</ol>
    </div>
    """


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "需要 macOS WebKit 和 Swift")
class FileDOMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        source = root / "fixture.swift"
        source.write_text(_HARNESS, encoding="utf-8")
        cls.runner = root / "fixture"
        subprocess.run(
            ["swiftc", str(source), "-o", str(cls.runner)], capture_output=True, check=True, timeout=30
        )

    def view(self, html, target, action, current=None):
        fixture = dict(
            html="<!doctype html><html><body>" + html + "</body></html>",
            target=target,
            current=current or target,
            action=action,
        )
        result = subprocess.run(
            [str(self.runner), str(_ROOT / "bggcli" / "files.js")],
            input=json.dumps(fixture),
            capture_output=True,
            text=True,
            timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def test_file_list_keeps_visible_metadata_and_next_link(self):
        view = self.view(_list(), _LIST, "files")
        self.assertEqual((view["page"], view["state"]), ("/files/thing/182874", "guest"))
        self.assertEqual(
            pages.files(view["rows"]),
            {
                "items": [
                    dict(
                        id=155409,
                        url=_DETAIL,
                        title="Official English Rules",
                        language="English",
                        date="2017年11月12日",
                    )
                ],
                "next": "https://boardgamegeek.com/files/thing/182874?page=4",
            },
        )

    def test_file_list_waits_for_the_requested_page(self):
        self.assertIsNone(self.view(_list(page=2), _LIST, "files"))

    def test_guest_detail_preserves_version_without_claiming_a_download(self):
        detail = _detail(_version("mfg3511_rules_v2_0", "PDF", "2017年11月12日"))
        view = self.view(detail, _DETAIL, "file")
        self.assertEqual(view["state"], "guest")
        self.assertFalse(any(row["path"] == "attachment" for row in view["rows"]))
        self.assertEqual(
            pages.file(view),
            {
                "game_id": 182874,
                "game": "Grand Austria Hotel",
                "title": "Official English Rules",
                "language": "English",
                "url": _DETAIL,
                "attachments": [
                    dict(
                        index=1,
                        name="mfg3511_rules_v2_0.pdf",
                        label="mfg3511_rules_v2_0.pdf",
                        date="2017年11月12日",
                        details="1.4MB · 9.9K Downloads",
                    )
                ],
            },
        )

    def test_signed_in_detail_keeps_each_version_and_only_the_attachment_number(self):
        detail = _detail(
            _version(
                "rulebook_v2",
                "PDF",
                "2017年11月12日",
                "/file/download_redirect/869432?signature=do-not-leak",
            ),
            _version(
                "rulebook_v1",
                "ZIP",
                "2017年11月1日",
                "/file/download_redirect/869011?signature=do-not-leak",
            ),
        )
        view = self.view(detail, _DETAIL, "get")
        self.assertEqual(view["state"], "signed_in")
        ids = [row["fileID"] for row in view["rows"] if row["path"] == "attachment"]
        self.assertEqual(ids, ["869432", "869011"])
        for secret in ("do-not-leak", "/file/download_redirect/"):
            self.assertNotIn(secret, json.dumps(view))
        versions = [(x["index"], x["name"], x["date"]) for x in pages.file(view)["attachments"]]
        self.assertEqual(
            versions, [(1, "rulebook_v2.pdf", "2017年11月12日"), (2, "rulebook_v1.zip", "2017年11月1日")]
        )

    def test_detail_ignores_the_wrong_file_page_and_external_attachment(self):
        detail = _detail(
            _version(
                "rulebook", "PDF", "2017年11月12日", "https://example.invalid/file/download_redirect/12"
            ),
            _version(
                "older",
                "PDF",
                "2017年11月1日",
                "https://user:secret@boardgamegeek.com/file/download_redirect/12",
            ),
        )
        view = self.view(detail, _DETAIL, "get")
        self.assertEqual(view["state"], "guest")
        self.assertTrue(pages.file(view)["attachments"])
        current = "https://boardgamegeek.com/filepage/19/some-other-file"
        self.assertIsNone(self.view(detail, _DETAIL, "get", current=current))


if __name__ == "__main__":
    unittest.main()
