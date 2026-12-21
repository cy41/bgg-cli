import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from bggcli import pages

_SITE = "https://boardgamegeek.com"
_SEARCH = _SITE + "/geeksearch.php?action=search&objecttype=boardgame&q=Fixture+Game"
_GAME_PATH = "/boardgame/812345/fixture-game"
_GAME = _SITE + _GAME_PATH
_SEARCH_HTML = f"""
<aside><a href="{_SITE}/boardgame/1/unrelated">Outside recommendation</a></aside>
<table id="collectionitems">
  <thead><tr><th>Thumbnail image</th><th>Title</th></tr></thead>
  <tbody>
    <tr><td><a href="{_GAME}"><span aria-label="Thumbnail image"></span></a></td>
      <td class="collection_objectname"><div><a href="{_GAME}">Fixture Game</a> <span>(2023)</span></div></td></tr>
    <tr><td></td><td class="collection_objectname"><a href="{_SITE}/boardgameexpansion/812346/fixture-more">Fixture More</a> <span>(2025)</span></td></tr>
    <tr hidden><td></td><td><a href="{_SITE}/boardgame/812347/hidden">Hidden game</a></td></tr>
  </tbody>
</table>
<footer><a href="{_SITE}/boardgame/2/also-unrelated">Another recommendation</a></footer>
"""
_GAME_HTML = f"""
<nav><a href="{_SITE}/boardgame/1/unrelated">Outside recommendation</a></nav>
<div class="game-header">
  <div class="game-header-title-info"><h1><a href="{_GAME}">Fixture Game</a> <span>(2023)</span></h1></div>
  <div class="game-header-body">
    <div class="gameplay-item"><h3>Number of Players</h3><p>1–4 Players</p><span>Community: 2</span></div>
    <div class="gameplay-item"><h3>Play Time</h3><p>30–60 Min</p></div>
    <div class="credits">
      <a href="{_SITE}/boardgamedesigner/809801/fixture-guild">Fixture Guild</a>
      <a href="{_SITE}/boardgamepublisher/809802/fixture-press">Fixture Press</a>
    </div>
  </div>
</div>
<overview-module>
  <div class="feature">
    <a href="{_SITE}/boardgamecategory/809803/fixture-category">Fixture Category</a>
    <a href="{_SITE}/boardgamemechanic/809804/fixture-drafting">Fixture Drafting</a>
    <a hidden href="{_SITE}/boardgamemechanic/809805/hidden">Hidden Mechanism</a>
    <a href="https://example.invalid/boardgamemechanic/809806/wrong-host">Outside Mechanism</a>
  </div>
  <wiki-module><div class="wiki_angular">
    <p><strong>Components</strong></p>
    <ul><li>2 punchboards</li><li hidden>Hidden component</li></ul>
    <p>Online Play</p><p>An unrelated line</p>
    <p><strong>DETAILED COMPONENTS:</strong></p>
    <p>Wood:</p><ul><li>8 markers (8 mm)</li></ul>
    <h4>Credits</h4><p>More unrelated prose</p>
  </div></wiki-module>
</overview-module>
<aside><a href="{_SITE}/boardgamemechanic/809807/related">Related Game Mechanism</a></aside>
"""

_DRIVER = r"""
import AppKit
import WebKit

struct Scenario: Decodable {
  let target: String
  let current: String
  let action: String
  let html: String
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
guard app.activationPolicy() == .prohibited else { exit(1) }
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let view = WKWebView(frame: NSRect(x: 0, y: 0, width: 1000, height: 800), configuration: config)
let arguments = CommandLine.arguments
let scenarios = try JSONDecoder().decode([Scenario].self, from: Data(contentsOf: URL(fileURLWithPath: arguments[1])))
let source = try String(contentsOfFile: arguments[2], encoding: .utf8)

final class Driver: NSObject, WKNavigationDelegate {
  var results: [Any] = []
  func next() {
    if results.count == scenarios.count {
      let data = try! JSONSerialization.data(withJSONObject: results)
      FileHandle.standardOutput.write(data)
      exit(0)
    }
    let csp = "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'\">"
    view.loadHTMLString(csp + scenarios[results.count].html, baseURL: nil)
  }
  func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
               decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
    decisionHandler(action.request.url?.scheme == "about" ? .allow : .cancel)
  }
  func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
    let scenario = scenarios[results.count]
    view.callAsyncJavaScript("const location = new URL(current); return (" + source + ")(target, action);",
      arguments: ["target": scenario.target, "current": scenario.current, "action": scenario.action],
      in: nil, in: .defaultClient) { result in
      switch result {
      case .success(let value):
        self.results.append(value ?? NSNull())
        DispatchQueue.main.async { self.next() }
      case .failure(let error):
        FileHandle.standardError.write(Data(error.localizedDescription.utf8))
        exit(1)
      }
    }
  }
}

let driver = Driver()
view.navigationDelegate = driver
DispatchQueue.main.async { driver.next() }
app.run()
"""


@skipUnless(sys.platform == "darwin" and shutil.which("swift"), "需要 macOS WebKit 与 Swift")
class CatalogDOMTests(TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures = {
            "search": (_SEARCH, _SEARCH, "search", _SEARCH_HTML),
            "wrong_query": (
                _SEARCH,
                _SEARCH.replace("Fixture+Game", "Another+Game"),
                "search",
                _SEARCH_HTML,
            ),
            "empty": (_SEARCH, _SEARCH, "search", "<main><p>No games found.</p></main>"),
            "game": (_GAME, _GAME, "game", _GAME_HTML),
            "components": (_GAME, _GAME, "components", _GAME_HTML),
            "wrong_game": (_GAME, _SITE + "/boardgame/1/unrelated", "game", _GAME_HTML),
            "incomplete": (_GAME, _GAME, "components", _GAME_HTML.split("<overview-module>")[0]),
        }
        cases = [
            dict(zip(("target", "current", "action", "html"), values)) for values in fixtures.values()
        ]
        with TemporaryDirectory() as folder:
            data = Path(folder) / "cases.json"
            data.write_text(json.dumps(cases), encoding="utf-8")
            source = Path(__file__).resolve().parents[1] / "bggcli" / "catalog.js"
            process = subprocess.run(
                ["swift", "-", str(data), str(source)],
                input=_DRIVER,
                text=True,
                capture_output=True,
                timeout=30,
            )
        if process.returncode:
            raise RuntimeError(process.stderr)
        cls.results = dict(zip(fixtures, json.loads(process.stdout)))

    def test_search_only_reads_visible_rows_from_results_table(self):
        result = self.results["search"]
        self.assertEqual(result["page"], "/geeksearch.php")
        self.assertEqual(result["state"], "public")
        games = pages.search(result["rows"])
        self.assertEqual(
            [(x["name"], x["year"], x["type"]) for x in games],
            [
                ("Fixture Game", 2023, "boardgame"),
                ("Fixture More", 2025, "boardgameexpansion"),
            ],
        )
        self.assertIsNone(self.results["wrong_query"])
        self.assertEqual(pages.search(self.results["empty"]["rows"]), [])

    def test_game_uses_canonical_title_and_its_own_metadata(self):
        result = pages.game(self.results["game"]["rows"], 812345, "game")
        self.assertEqual(
            result,
            {
                "name": "Fixture Game",
                "id": 812345,
                "url": _GAME,
                "year": 2023,
                "players": "1–4",
                "playtime": "30–60",
                "mechanics": ["Fixture Drafting"],
                "categories": ["Fixture Category"],
                "designers": ["Fixture Guild"],
                "publishers": ["Fixture Press"],
            },
        )
        self.assertIsNone(self.results["wrong_game"])

    def test_components_stay_in_visible_wiki_sections(self):
        result = pages.game(self.results["components"]["rows"], 812345, "components")
        self.assertEqual(result["components"], ["2 punchboards", "Wood:", "8 markers (8 mm)"])
        self.assertIsNone(self.results["incomplete"])
