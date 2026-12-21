"""离线验证图片下载编排和命令行，所有测试均使用合成图片。"""

import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import cli, gallery, images, originals, web
from tests.test_gallery import png


class ImageCommands(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        setting = patch.dict(os.environ, BGG_LOCALE="zh", BGG_HOME=work.name)
        setting.start()
        self.addCleanup(setting.stop)
        self.game = web.SITE + "/boardgame/42/fixture"
        self.header = dict(id=42, name="Fixture", url=self.game, gallery=self.game + "/images")
        self.items = [
            dict(id=i, title=name, url=f"{web.SITE}/image/{i}/fixture")
            for i, name in enumerate(("Example cards", "White dice", "Main board"), 10)
        ]

    def run_cli(self, *argv, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = cli.main(["images", "42", *argv, "--json"])
        self.assertEqual(status, expected, err.getvalue())
        self.assertNotIn("private-cdn", out.getvalue() + err.getvalue())
        return json.loads((err if status == 1 else out).getvalue())

    def picture(self, i):
        return dict(self.items[i], width=1, height=1), "private-cdn", [self.items[(i + 1) % 3]["url"]]

    def downloader(self, url, number, folder):
        src = folder / "image.png"
        src.write_bytes(png(number))
        return src, 1, 1

    @patch("bggcli.images.public.Reader.read")
    def test_browser_uses_current_overview_and_extracts_image_ids(self, browser):
        browser.return_value = dict(self.header, images=[dict(title="Cards", url=self.items[0]["url"])])
        result = self.run_cli("--match", "card")
        self.assertEqual(result["images"][0]["id"], 10)
        self.assertEqual(result["scope"], "overview")
        browser.assert_called_once()

    @patch("bggcli.images.time.sleep")
    @patch("bggcli.images.public.Reader.read")
    def test_reads_again_after_page_number_changes_before_thumbnails(self, browser, sleep):
        first = dict(images=self.items[:2], total=3, next=2)
        second = dict(images=self.items[2:], total=3, next=None)
        browser.side_effect = [self.header, first, first, second]
        result = self.run_cli("--all")
        self.assertEqual(result["images"], self.items)
        self.assertEqual(result["total"], 3)
        sleep.assert_called_once()

    @patch("bggcli.images.time.sleep")
    @patch("bggcli.images.public.Reader.read")
    def test_never_claims_success_when_page_is_incomplete(self, browser, _):
        browser.side_effect = [self.header, dict(images=self.items[:2], total=3, next=None)]
        result = self.run_cli("--all", "--download", expected=1)
        self.assertIn("2 / 3", result["error"])

    @patch("bggcli.images.public.Reader.read")
    def test_single_then_offline_classification_then_cache(self, browser):
        browser.return_value = self.picture(0)
        with patch.object(originals, "fetch", self.downloader):
            result = self.run_cli("--image", "10")
        self.assertEqual(result["downloaded"], 1)
        self.assertTrue(Path(result["image"]["path"]).is_file())
        self.assertEqual(result["image"]["id"], 10)
        self.assertEqual(result["counts"]["cards"], 1)
        self.assertEqual(self.run_cli("--categorize", "10", "aids")["counts"]["aids"], 1)
        self.assertEqual(self.run_cli("--image", "10")["cached"], 1)
        self.assertEqual(self.run_cli("--local")["count"], 1)
        browser.assert_called_once()
        self.assertNotIn("private-cdn", Path(result["manifest"]).read_text())

    @patch("bggcli.images.public.Reader.read")
    def test_stop_on_rate_limit_no_signatures_in_output(self, browser):
        browser.side_effect = [dict(self.header, images=self.items), self.picture(0)]
        with patch.object(originals, "fetch", side_effect=originals.Blocked("429")):
            result = self.run_cli("--download", expected=5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["remaining"], 2)
        self.assertEqual(result["failed"][0]["id"], 10)
        self.assertFalse(gallery.existing(42))

    @patch("bggcli.images.public.Reader.read")
    def test_verify_exact_pixel_dimensions(self, browser):
        info, link, adjacent = self.picture(0)
        browser.return_value = dict(info, width=222), link, adjacent
        with patch.object(originals, "fetch", self.downloader):
            result = self.run_cli("--image", "10", expected=5)
        self.assertEqual(result["count"], 0)
        self.assertIn("像素", result["failed"][0]["reason"])

    @patch("bggcli.images.public.Reader.read")
    def test_batch_uses_background_reader_and_verified_ids(self, browser):
        browser.side_effect = [self.picture(i) for i in range(3)]
        with patch.object(originals, "fetch", self.downloader):
            result = images.download(42, self.items)
        self.assertEqual(result["downloaded"], 3)
        self.assertEqual(browser.call_args_list[1].kwargs["image_id"], 11)

    @patch("bggcli.images.public.Reader.read")
    def test_rejects_unrelated_page_before_navigation(self, browser):
        bad = dict(self.items[0], url="https://example.org/image/10/fixture")
        result = images.download(42, [bad])
        self.assertFalse(result["ok"])
        browser.assert_not_called()

    @patch("bggcli.images.public.Reader.read")
    def test_resume_uses_only_leftover_ids_and_keeps_previous_classifications(self, reader):
        reader.side_effect = [
            dict(self.header, images=self.items),
            self.picture(0),
            images.public.Unavailable("页面要求验证"),
        ]
        with patch.object(originals, "fetch", self.downloader):
            first = self.run_cli("--download", expected=5)
            self.assertEqual((first["downloaded"], first["remaining"]), (1, 1))
            progress = self.run_cli("--progress")
            self.assertEqual(progress["missing"], [11, 12])
            self.assertEqual(progress["verified"], 1)
            reader.side_effect = [self.picture(1), self.picture(2)]
            second = self.run_cli("--resume")
        self.assertEqual((second["downloaded"], second["cached"]), (2, 1))
        result = self.run_cli("--categorize", "10,11", "storage")
        self.assertEqual(result["counts"]["storage"], 2)
        self.assertEqual(self.run_cli("--resume")["cached"], 3)
        self.assertEqual(reader.call_count, 5)

    def test_invalid_resume_cannot_open_url(self):
        plan = images._pending(42)
        plan.parent.mkdir(parents=True)
        for fake in (
            None,
            "x",
            dict(self.items[0], url="https://example.org/image/10"),
            dict(self.items[0], url=self.items[1]["url"]),
        ):
            plan.write_text(json.dumps(dict(id=42, images=[fake])))
            self.assertIn("不完整", self.run_cli("--resume", expected=1)["error"])

    @patch("bggcli.web.browser", side_effect=AssertionError("图片命令不得回退 Chrome"))
    @patch("bggcli.images.public.Reader.read")
    def test_photo_detail_url_and_no_foreground_fallback(self, reader, chrome):
        reader.side_effect = images.public.Unavailable("网站验证")
        out = self.run_cli("--image", self.items[0]["url"] + "?foo=sensitive", expected=5)
        self.assertNotIn("sensitive", json.dumps(out))
        self.assertIn("网站验证", out["failed"][0]["reason"])
        reader.assert_called_once_with("picture", self.items[0]["url"], 42, image_id=10)
        chrome.assert_not_called()

    @patch("bggcli.images.public.subprocess.Popen")
    def test_disconnected_stays_disconnected(self, start):
        web.home().mkdir(exist_ok=True)
        (web.home() / ".disconnected").touch()
        result = self.run_cli("--image", "10", expected=5)
        self.assertIn("断开", result["failed"][0]["reason"])
        start.assert_not_called()

    def test_webkit_has_no_window_and_ephemeral_store(self):
        source = Path(images.public.__file__).with_suffix(".swift").read_text()
        self.assertIn("guard app.activationPolicy() == .prohibited", source)
        self.assertIn("websiteDataStore = .nonPersistent()", source)
        for forbidden in ("NSWindow(", ".activate(", "kAXRaiseAction", "NSWorkspace.shared.open"):
            self.assertNotIn(forbidden, source)
