"""无窗口公开页面、后台扩展和附件交接的回归测试。"""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

from bggcli import native, public, web

_SEARCH = web.SITE + "/geeksearch.php?action=search&objecttype=boardgame&q=fixture"
_FILE = web.SITE + "/filepage/23/fixture-rules"


def file_info():
    return {
        "game_id": 45,
        "url": _FILE,
        "game": "Fixture Game",
        "title": "Fixture Rules",
        "language": "English",
        "attachments": [
            {"index": 1, "name": "first.txt", "date": "2023", "details": "First edition"},
            {"index": 2, "name": "second.txt", "date": "2024", "details": "Second edition"},
        ],
    }


class BackgroundTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.start_patch(patch.dict(os.environ, BGG_HOME=str(self.base), BGG_TOKEN="fixture-token"))
        self.request = self.start_patch(
            patch.object(native, "request", side_effect=AssertionError("出现意外桥接请求"))
        )
        self.popen = self.start_patch(
            patch.object(public.subprocess, "Popen", side_effect=AssertionError("出现意外进程"))
        )
        self.run_command = self.start_patch(
            patch.object(public.subprocess, "run", side_effect=AssertionError("出现意外命令"))
        )
        self.start_patch(patch.object(public.time, "sleep"))

    def start_patch(self, replacement):
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def simulate_webkit(self, reply, *, ready=True):
        process = Mock()
        process.stdout.readline.return_value = json.dumps(reply) + "\n"
        self.popen.side_effect = None
        self.popen.return_value = process
        self.start_patch(patch.object(public.sys, "platform", "darwin"))
        self.start_patch(
            patch.object(
                public.select, "select", return_value=([process.stdout] if ready else [], [], [])
            )
        )
        return process

    def test_search_launches_only_headless_webkit_and_strips_token(self):
        process = self.simulate_webkit(
            {
                "page": "/geeksearch.php",
                "state": "public",
                "rows": [
                    {"role": "Heading", "text": "Thumbnail image", "path": ""},
                    {"role": "Link", "text": "Fixture Game", "path": "/boardgame/45/fixture"},
                    {"role": "StaticText", "text": "(2024)", "path": ""},
                ],
            }
        )
        items = web._run("search", _SEARCH, self.base)
        self.assertEqual([(item["id"], item["year"]) for item in items], [(45, 2024)])

        self.popen.assert_called_once()
        source = Path(public.__file__).resolve().with_suffix(".swift")
        command = self.popen.call_args.args[0]
        self.assertIn(
            command[:-1], [["swift", str(source)], [str(source.parents[1] / "output/bin/public")]]
        )
        self.assertEqual(command[-1], str(source.parent))
        self.assertNotIn("BGG_TOKEN", self.popen.call_args.kwargs["env"])
        self.assertEqual(
            json.loads(process.stdin.write.call_args.args[0]), {"url": _SEARCH, "action": "search"}
        )
        process.wait.assert_called_once_with(2)
        self.request.assert_not_called()
        self.run_command.assert_not_called()

    def test_status_login_logout_only_use_bridge_or_local_marker(self):
        self.request.side_effect = [{"session": "guest"}, {"session": "signed_in"}]
        self.assertEqual(
            web._run("status", web.SITE, self.base), {"session": "guest", "via": "chrome-extension"}
        )
        self.assertEqual(
            web._run("logout", web.SITE, self.base), {"session": "disconnected", "via": "local"}
        )
        self.assertTrue((self.base / ".disconnected").is_file())
        self.assertEqual(
            web._run("status", web.SITE, self.base), {"session": "disconnected", "via": "local"}
        )
        with self.assertRaisesRegex(ValueError, "已断开"):
            web._run("search", _SEARCH, self.base)
        self.assertEqual(
            web._run("login", web.SITE, self.base), {"session": "signed_in", "via": "chrome-extension"}
        )
        self.assertFalse((self.base / ".disconnected").exists())
        self.assertEqual(self.request.call_args_list, [call({"action": "status"}, None)] * 2)
        self.popen.assert_not_called()
        self.run_command.assert_not_called()

    def test_account_network_failure_does_not_request_sign_in(self):
        self.request.side_effect = None
        self.request.return_value = {"error": "ACCOUNT_NETWORK"}
        for action in ("status", "login"):
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, "登录检查失败"):
                web._run(action, web.SITE, self.base)
        self.popen.assert_not_called()
        self.run_command.assert_not_called()

    def test_missing_extension_reports_unavailable_without_opening_anything(self):
        self.request.side_effect = native.Disconnected()
        for action in ("status", "login"):
            with self.subTest(action=action):
                status = web._run(action, web.SITE, self.base)
                self.assertEqual(
                    status,
                    {
                        "session": "unavailable",
                        "extension": str(web.EXTENSION),
                        "via": "chrome-extension",
                    },
                )
        self.popen.assert_not_called()
        self.run_command.assert_not_called()

    def test_webkit_unavailable_never_falls_back_to_a_browser(self):
        with (
            patch.object(public.sys, "platform", "linux"),
            self.assertRaisesRegex(public.Unavailable, "macOS WebKit"),
        ):
            web._run("search", _SEARCH, self.base)
        self.popen.assert_not_called()
        self.request.assert_not_called()
        self.run_command.assert_not_called()

    def test_public_page_error_prevents_download(self):
        self.simulate_webkit({"error": "页面需要验证"})
        target = self.base / "attachment"
        with self.assertRaisesRegex(public.Unavailable, "页面需要验证"):
            web._run("get", _FILE, self.base, index=1, game=45, target=target)
        self.assertFalse(target.exists())
        self.request.assert_not_called()
        self.run_command.assert_not_called()

    def test_public_timeout_stops_without_chrome_fallback(self):
        self.simulate_webkit({}, ready=False)
        with self.assertRaisesRegex(public.Unavailable, "读取公开页面超时"):
            web._run("search", _SEARCH, self.base)
        self.popen.assert_called_once()
        self.request.assert_not_called()
        self.run_command.assert_not_called()

    def test_get_checks_file_page_game_and_attachment_before_bridge(self):
        target = self.base / "attachment"
        for page, index, game, error in (
            (web.SITE + "/filepage/99", 1, 45, "文件页编号不一致"),
            (_FILE, 1, 99, "游戏与 --game 不符"),
            (_FILE, None, 45, "多个版本"),
            (_FILE, 3, 45, "附件序号超出范围"),
        ):
            with self.subTest(page=page, index=index, game=game):
                reader = Mock()
                reader.read.return_value = dict(file_info(), url=page)
                with self.assertRaisesRegex(ValueError, error):
                    web._run(
                        "get", _FILE, self.base, reader=reader, index=index, game=game, target=target
                    )
                reader.read.assert_called_once_with("file", _FILE, None)
        self.request.assert_not_called()
        self.popen.assert_not_called()
        self.assertFalse(target.exists())

    def test_get_rejects_legacy_or_unverified_session_before_transfer(self):
        reader = Mock()
        reader.read.return_value = file_info()
        self.request.side_effect = None
        for mode, version, session, reason in (
            ("dedicated", "1.2.1", "signed_in", "重新加载"),
            ("single", "1.2.0", "signed_in", "重新加载"),
            ("background", "1.3.0", "signed_in", "重新加载"),
            ("background", "1.3.2", "signed_in", "重新加载"),
            ("background", "1.3.3", "signed_in", "重新加载"),
            ("background", None, "signed_in", "重新加载"),
            ("background", "1.4.0", "guest", "登录已失效"),
            ("background", "1.4.0", "verification_required", "人工验证"),
        ):
            with self.subTest(mode=mode, version=version, session=session):
                self.request.reset_mock()
                self.request.return_value = dict(mode=mode, extension_version=version, session=session)
                with self.assertRaisesRegex(ValueError, reason):
                    web._run(
                        "get",
                        _FILE,
                        self.base,
                        reader=reader,
                        index=1,
                        game=45,
                        target=self.base / "file",
                    )
                count = 2 if session == "guest" else 1
                self.assertEqual(self.request.call_args_list, [call({"action": "status"}, None)] * count)

    def test_download_rejects_incomplete_content_and_translates_bridge_errors(self):
        target = self.base / "attachment"
        reader = Mock()
        reader.read.return_value = file_info()
        status = dict(mode="background", extension_version="1.4.0", session="signed_in")
        for response, error in (
            ({"error": "SIGN_IN"}, "登录已失效"),
            ({"error": "VERIFY"}, "需要人工验证"),
            ({"error": "NETWORK"}, "后台获取附件失败"),
            ({"error": "ACCOUNT_NETWORK"}, "登录检查失败"),
            ({"error": "CATALOG_NETWORK"}, "公开文件清单请求失败"),
            ({"error": "LINK_NETWORK"}, "获取授权下载地址失败"),
            ({"error": "TRANSFER_NETWORK"}, "已取得授权下载地址，但附件传输失败"),
            ({"error": "LINK_VERIFY"}, "领取附件链接时"),
            ({"error": "LINK_DENIED"}, "拒绝签发.*HTTP 403"),
            ({"error": "NO_WINDOW"}, "普通窗口"),
            ({"error": "TAB_TAKEN"}, "保留"),
            ({"error": "TAB_CLOSED"}, "临时标签已关闭"),
            ({"error": "TAB_TIMEOUT"}, "文件页加载超时"),
            ({"error": "TAB_CLEANUP"}, "自动关闭"),
            ({"error": "CATALOG_DENIED"}, "拒绝查询"),
            ({"error": "TRANSFER_VERIFY"}, "附件传输时"),
            ({"error": "TRANSFER_DENIED"}, "下载入口拒绝"),
            ({"error": "STORAGE_DENIED"}, "存储服务"),
            ({"error": "DOWNLOAD_LIMIT"}, "账号下载额度或频率受限，请稍后再试"),
            ({"error": "NO_ACCESS"}, "未授权本次请求"),
            ({"done": True, "bytes": 30}, "附件内容不完整"),
        ):
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, error):
                attempts = 2 if response.get("error") == "TAB_TIMEOUT" else 1
                self.request.side_effect = [status] + [response] * attempts
                if response.get("error") == "SIGN_IN":
                    self.request.side_effect = [status, response, *[dict(status, session="guest")] * 2]
                web._run("get", _FILE, self.base, reader=reader, index=2, game=45, target=target)
        self.request.side_effect = [status, {"done": True, "bytes": 30}]
        target.write_bytes(b"partial")
        with self.assertRaisesRegex(ValueError, "附件内容不完整"):
            web._run("get", _FILE, self.base, reader=reader, index=2, game=45, target=target)
        self.request.assert_called_with(
            {"action": "get", "file_id": 23, "game": 45, "index": 2, "filename": "second.txt"},
            target,
        )
        self.run_command.assert_not_called()

    def test_swift_helper_declares_nonpersistent_windowless_configuration(self):
        source = Path(public.__file__).with_suffix(".swift").read_text(encoding="utf-8")
        self.assertIn("setActivationPolicy(.prohibited)", source)
        self.assertIn("websiteDataStore = .nonPersistent()", source)
        self.assertNotRegex(source, r"\b(?:NSWindow|NSPanel)\s*\(")
        self.assertNotRegex(source, r"\.(?:activate|makeKeyAndOrderFront|orderFront)\s*\(")
