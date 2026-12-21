"""命令边界、资料来源和登录行为回归。"""

import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import auth, cli, library, native, public, setup, web

_REAL_POPEN = subprocess.Popen
_FILE = web.SITE + "/filepage/23"
_BYTES = b"A game calls for one card."


class CLITests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, BGG_LOCALE="zh", BGG_HOME=str(self.root / "library"), BGG_TOKEN="")
        env.start()
        self.addCleanup(env.stop)
        process = patch.object(
            subprocess, "Popen", side_effect=AssertionError("CLI 测试不启动浏览器或助手")
        )
        process.start()
        self.addCleanup(process.stop)
        request = patch.object(native, "request", side_effect=AssertionError("CLI 测试不连接真实桥接"))
        self.request = request.start()
        self.addCleanup(request.stop)
        registration = patch.object(setup, "install")
        self.install = registration.start()
        self.addCleanup(registration.stop)
        grace = patch.object(auth, "BRIDGE_GRACE", 0)
        grace.start()
        self.addCleanup(grace.stop)

    def run_bgg(self, *args, expected=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main([*args, "--json"])
        self.assertEqual(code, expected, stderr.getvalue())
        return json.loads((stderr if code == 1 else stdout).getvalue())

    def test_entry_from_another_working_directory(self):
        path = Path(__file__).resolve().parents[1] / "bgg"
        with patch.object(subprocess, "Popen", _REAL_POPEN):
            result = subprocess.run(
                [sys.executable, "-B", str(path), "--json", "list", "1"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=True,
            )
        self.assertEqual(json.loads(result.stdout), {"items": []})

    def test_url_kind_and_domain_boundaries(self):
        url = "https://boardgamegeek.com/filepage/34/some-file"
        self.assertEqual(web.reference(url + "?foo=abc#x", "file"), (34, url))
        for ref in (
            "https://boardgamegeek.com.ex.org/filepage/1",
            "http://boardgamegeek.com/filepage/34",
            "https://boardgamegeek.com/boardgame/34",
            "https://evil@boardgamegeek.com/filepage/34",
            0,
            "../",
        ):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                web.reference(ref, "file")
        self.assertIn("error", self.run_bgg("game", url, expected=1))

    def test_disconnect_is_local_and_explicit_reconnect_required(self):
        self.assertEqual(self.run_bgg("logout")["via"], "local")
        status = self.run_bgg("status")
        self.assertEqual(status["session"], "disconnected")
        self.assertFalse(status["api_token_configured"])
        self.assertIn("断开", self.run_bgg("files", "12", expected=1)["error"])
        self.request.assert_not_called()
        ready = dict(mode="background", extension_version="1.4.0", session="signed_in")
        self.request.side_effect = [ready, ready]
        login = self.run_bgg("login")
        self.assertEqual(login["session"], "signed_in")
        self.assertEqual(login["via"], "chrome-extension")
        self.assertEqual(self.run_bgg("status")["session"], "signed_in")
        self.assertEqual(self.request.call_count, 2)
        self.request.assert_called_with({"action": "status"}, None)

    def test_status_and_login_signal_when_the_bridge_is_unavailable(self):
        self.request.side_effect = native.Disconnected()
        for action in ("status", "login"):
            with self.subTest(action=action):
                result = self.run_bgg(action, expected=6)
                self.assertEqual(result["session"], "unavailable")
                self.assertEqual(result["extension"], str(web.EXTENSION))
        self.request.side_effect = None
        for state in (
            "guest",
            "verification_required",
            "recently_verified",
            "host_missing",
            "host_busy",
            "host_visible",
        ):
            with self.subTest(state=state):
                self.request.return_value = {"session": state}
                self.assertEqual(self.run_bgg("status", expected=6)["session"], state)

    def test_background_session_diagnostics_do_not_request_a_tab(self):
        self.request.side_effect = None
        for session, expected, label in (
            ("signed_in", 0, "已登录"),
            ("guest", 6, "登录 https://boardgamegeek.com/login"),
            ("verification_required", 6, "人工验证"),
        ):
            with self.subTest(session=session):
                response = dict(mode="background", extension_version="1.4.0", session=session)
                self.request.return_value = response
                result = self.run_bgg("login", expected=expected)
                self.assertEqual({key: result[key] for key in response}, response)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(cli.main(["status"]), expected)
                self.assertIn("扩展 1.4.0 · 临时后台标签", output.getvalue())
                self.assertIn(label, output.getvalue())
                self.assertNotRegex(output.getvalue(), "专用页|#bgg-cli|chrome://extensions")

    def test_old_background_mode_needs_new_download_link_support(self):
        self.request.side_effect = None
        self.request.return_value = dict(
            mode="background", session="signed_in", extension_version="1.3.0"
        )
        result = self.run_bgg("status")
        self.assertIn("chrome://extensions", result["hint"])

    def test_legacy_modes_only_offer_a_one_time_extension_reload(self):
        self.request.side_effect = None
        for mode, session, expected in (
            ("dedicated", "signed_in", 0),
            ("waiting", "host_missing", 6),
            ("single", "recently_verified", 6),
        ):
            with self.subTest(mode=mode):
                self.request.return_value = dict(mode=mode, session=session, extension_version="1.2.2")
                result = self.run_bgg("status", expected=expected)
                self.assertEqual(result["mode"], mode)
                self.assertIn("chrome://extensions", result["hint"])
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(cli.main(["status"]), expected)
                self.assertEqual(output.getvalue().count("chrome://extensions"), 1)
                self.assertNotRegex(output.getvalue(), "专用页|#bgg-cli|点扩展")

    @patch.object(public.Reader, "read", autospec=True)
    def test_pages_reuse_webkit_reader_deduplicate_filter_and_stop(self, read):
        def page(i):
            return {
                "id": i,
                "title": "Game rules" if i != 2 else "Errata",
                "language": "English" if i != 3 else "French",
            }

        read.side_effect = [
            dict(items=[page(1), page(2)], next="next"),
            dict(items=[page(1), page(3), page(4)], next=None),
        ]
        result = self.run_bgg("rules", "123", "--lang", "en", "--pages", "4")
        self.assertEqual([(x["id"], x["page"]) for x in result["items"]], [(1, 1), (4, 2)])
        self.assertEqual(result["via"], "webkit")
        self.assertEqual(read.call_count, 2)
        first, second = (entry.args for entry in read.call_args_list)
        self.assertIs(first[0], second[0])
        self.assertEqual(first[1:], ("files", web.SITE + "/files/thing/123?page=1", None))
        self.assertEqual(second[1:], ("files", web.SITE + "/files/thing/123?page=2", None))
        self.assertIsNone(result["next"])
        self.request.assert_not_called()

    def attachment_page(self, *names):
        return dict(
            game_id=5,
            url=_FILE,
            game="Fixture Game",
            title="Rules",
            attachments=[
                dict(name=name, index=index, date="2024", details="Fixture")
                for index, name in enumerate(names, 1)
            ],
            language="English",
        )

    def transfer(self, payload, target):
        if payload["action"] == "status":
            return dict(mode="background", extension_version="1.4.0", session="signed_in")
        target.write_bytes(_BYTES)
        return {"done": True, "bytes": len(_BYTES)}

    @patch.object(public.Reader, "read", autospec=True)
    def test_download_source_cache_refresh_and_recovery(self, read):
        read.side_effect = lambda *_: self.attachment_page("game.txt")
        self.request.side_effect = self.transfer
        first = self.run_bgg("get", "23", "--game", "5")
        self.assertFalse(first["cached"])
        self.assertEqual(first["via"], "chrome-extension")
        stored = Path(first["path"])
        self.assertEqual(stored.read_bytes(), _BYTES)
        self.assertEqual(read.call_args.args[1:], ("file", _FILE, None))
        self.assertEqual(
            self.request.call_args.args[0],
            {
                "action": "get",
                "file_id": 23,
                "game": 5,
                "index": 1,
                "filename": "game.txt",
            },
        )
        self.assertFalse(self.request.call_args.args[1].exists())

        cached = self.run_bgg("get", "23")
        self.assertTrue(cached["cached"])
        self.assertEqual(cached["via"], "cache")
        read.assert_called_once()
        self.assertEqual(self.request.call_count, 2)
        hit = self.run_bgg("find", "5", "card", "--source", first["sha256"][:12])["hits"][0]
        self.assertEqual(
            hit["sources"],
            [
                {
                    "type": "bgg",
                    "file_id": 23,
                    "url": _FILE,
                    "title": "Rules",
                    "index": 1,
                    "count": 1,
                    "date": "2024",
                    "language": "English",
                }
            ],
        )
        self.assertEqual(hit["page"], 1)
        again = self.run_bgg("get", "23", "--refresh")
        self.assertTrue(again["duplicate"])
        self.assertFalse(again["cached"])
        self.assertEqual(again["sha256"], first["sha256"])
        for result, label in (
            (first, "Chrome 已联网下载 · 已归档"),
            (cached, "命中本地缓存"),
            (again, "Chrome 已联网下载 · 已有相同文件"),
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli.render("get", result)
            self.assertTrue(output.getvalue().startswith(label))
        self.assertEqual(read.call_count, 2)
        self.assertEqual(self.request.call_count, 4)

        stored.write_bytes(b"damaged")
        recovered = self.run_bgg("get", "23")
        self.assertFalse(recovered["cached"])
        self.assertEqual(stored.read_bytes(), _BYTES)
        self.assertEqual(self.request.call_count, 6)

    @patch.object(public.Reader, "read", autospec=True)
    def test_attachment_choice_is_required_even_if_first_version_is_cached(self, read):
        read.side_effect = lambda *_: self.attachment_page("first.txt", "second.txt")
        self.request.side_effect = self.transfer
        details = self.run_bgg("file", "23")
        self.assertEqual(details["via"], "webkit")
        self.assertEqual([item["index"] for item in details["attachments"]], [1, 2])
        self.request.assert_not_called()
        self.run_bgg("get", "23", "--index", "1")
        self.assertTrue(self.run_bgg("get", "23", "--index", "1")["cached"])
        self.assertIn("多个版本", self.run_bgg("get", "23", expected=1)["error"])
        self.assertEqual(self.request.call_count, 2)

    @patch.object(public.Reader, "read", autospec=True)
    def test_get_page_error_is_reported_without_bridge_or_archive(self, read):
        read.side_effect = public.Unavailable("无法核对 BGG 文件页中的附件。")
        self.assertIn("无法核对", self.run_bgg("get", "23", expected=1)["error"])
        read.assert_called_once()
        self.request.assert_not_called()
        self.assertEqual(list(library.entries(5)), [])

    @patch.object(public.Reader, "read", autospec=True)
    def test_forced_refresh_never_uses_cache_after_a_bridge_failure(self, read):
        read.return_value = self.attachment_page("game.txt")
        self.request.side_effect = self.transfer
        first = self.run_bgg("get", "23")
        self.request.side_effect = native.Disconnected()
        self.assertIn("未连接", self.run_bgg("get", "23", "--refresh", expected=1)["error"])
        self.request.side_effect = None
        errors = {
            "CONFIRM_PAGE": "chrome://extensions",
            "HOST_MISSING": "chrome://extensions",
            "HOST_VISIBLE": "chrome://extensions",
            "HOST_BUSY": "chrome://extensions",
            "SIGN_IN": "登录已失效",
            "VERIFY": "人工验证",
            "UNSUPPORTED": "后台下载入口",
        }
        for code, message in errors.items():
            with self.subTest(code=code):
                self.request.return_value = {"error": code}
                error = self.run_bgg("get", "23", "--refresh", expected=1)["error"]
                self.assertIn(message, error)
                self.assertNotRegex(error, "专用页|#bgg-cli|点扩展")
                if code in {"SIGN_IN", "VERIFY", "UNSUPPORTED"}:
                    self.assertNotIn("chrome://extensions", error)
        self.assertEqual(self.run_bgg("get", "23")["sha256"], first["sha256"])
        self.assertEqual(self.request.call_count, 3 + len(errors))

    def test_long_name_preserved_and_classified(self):
        name = "Long Game Name - Visual Reference for Staff and Guests Sorted by Number and Color.txt"
        path = self.root / name
        path.write_text("reference")
        self.assertEqual(self.run_bgg("add", "7", str(path))["name"], name)
        self.assertEqual(library.classify("Rules for the Card Game"), "rules")

    def test_bad_card_table_nonzero(self):
        file = self.root / "cards.tsv"
        file.write_text("牌号\n49\n49\n")
        data = self.run_bgg("check-cards", str(file), "--range", "49", "50", expected=3)
        self.assertEqual(data["duplicates"], [49])
        self.assertEqual(data["missing"], [50])
