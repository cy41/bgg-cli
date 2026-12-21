"""离线验证 CLI 语言切换、帮助、诊断、归档与数据筛选。"""

import contextlib
import io
import json
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import cli, native, web
from bggcli.i18n import using


class LanguageTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "library"
        env = patch.dict(os.environ, BGG_HOME=str(self.home), BGG_LOCALE="", BGG_TOKEN="")
        env.start()
        self.addCleanup(env.stop)
        for target in ("subprocess.Popen", "bggcli.native.request"):
            stub = patch(target, side_effect=AssertionError("语言测试不联网，不操作 Chrome"))
            stub.start()
            self.addCleanup(stub.stop)

    def call(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                result = cli.main(list(args))
            except SystemExit as ex:
                result = ex.code
        self.assertEqual(result, code, (args, err.getvalue()))
        return (err if code in (1, 2) else out).getvalue().strip()

    def state(self, *args):
        return json.loads(self.call("language", *args, "--json"))

    def test_english_default_and_read_only_lookup(self):
        with patch.dict(os.environ, LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8"):
            self.assertEqual(self.state(), dict(locale="en", source="default", saved=None))
            self.assertEqual(self.call("list", "8"), "No matches.")
            self.assertIn("No matches.", self.call("--locale", "en", "list", "8"))
            self.assertIn("无匹配", self.call("list", "8", "--locale=zh-CN"))
        self.assertFalse(self.home.exists())

    def test_save_override_and_reset_per_library(self):
        self.assertIn("简体中文", self.call("language", "zh-CN"))
        self.assertEqual(self.state(), dict(locale="zh", source="saved", saved="zh"))
        pref = self.home / ".locale"
        self.assertEqual(stat.S_IMODE(pref.stat().st_mode), 0o600)
        with patch.dict(os.environ, BGG_LOCALE="en"):
            self.assertEqual(self.state(), dict(locale="en", source="environment", saved="zh"))
            self.assertEqual(self.state("--locale", "zh"), dict(locale="zh", source="flag", saved="zh"))
            self.assertIn("BGG_LOCALE", self.call("language"))
        with patch.dict(os.environ, BGG_HOME=str(self.home / "another")):
            self.assertEqual(self.state()["source"], "default")
        self.assertIn("无匹配", self.call("list", "8"))
        self.assertIn("English", self.call("language", "en"))
        self.assertEqual(self.state()["source"], "saved")
        self.assertEqual(self.state("reset"), dict(locale="en", source="default", saved=None))
        self.assertFalse(pref.exists())

    def test_bad_preference_and_symlink_do_not_overwrite_files(self):
        self.home.mkdir()
        path = self.home / ".locale"
        path.write_bytes(b"\xff")
        self.assertEqual(self.state()["locale"], "en")
        self.state("reset")
        original = self.home / "unrelated"
        original.write_text("zh")
        path.symlink_to(original)
        self.assertEqual(self.state()["locale"], "en")
        for value in ("zh", "reset"):
            self.assertIn("in use", self.call("language", value, code=1))
        self.assertEqual(original.read_text(), "zh")
        self.assertTrue(path.is_symlink())

    def test_help_and_argument_errors(self):
        for cmd in (
            "language",
            "game",
            "search",
            "files",
            "rules",
            "file",
            "get",
            "images",
            "add",
            "fetch",
            "list",
            "find",
            "check-cards",
            "components",
            "setup",
            "login",
            "keepalive",
            "logout",
            "status",
        ):
            with self.subTest(cmd=cmd):
                english = self.call(cmd, "--help")
                self.assertTrue(english.startswith(f"usage: bgg {cmd} "))
                self.assertNotRegex(english, r"[\u4e00-\u9fff]")
                chinese = self.call(cmd, "--help", "--locale", "zh")
                self.assertTrue(chinese.startswith(f"用法 bgg {cmd} "))
                self.assertIn("显示帮助", chinese)
        self.assertIn("invalid choice", self.call("language", "es", code=2))
        self.assertIn("无效选项", self.call("rules", "1", "--pages", "6", "--locale", "zh", code=2))
        self.assertIn("缺少", self.call("--locale", "zh", "get", code=2))
        self.assertIn("en or zh", self.call("--locale", "xx", "language", "zh", code=2))
        self.assertEqual(self.state()["source"], "default")

    def test_original_title_and_file_filter_are_independent(self):
        result = {
            "page": 1,
            "next": None,
            "items": [
                {"id": 1, "title": "Rules · 规则", "language": "English"},
                {"id": 2, "title": "规则", "language": "Chinese"},
            ],
        }
        with patch.object(cli, "browser", return_value=result):
            command = ("rules", "182874", "--lang", "en", "--json")
            en = json.loads(self.call(*command))
            zh = json.loads(self.call("--locale", "zh", *command))
        self.assertEqual(en, zh)
        self.assertEqual([r["title"] for r in en["items"]], ["Rules · 规则"])

    def test_cli_message_and_machine_state(self):
        with patch.object(
            cli, "browser", return_value={"session": "guest", "extension_version": "1.3.0"}
        ):
            en = json.loads(self.call("status", "--json", code=6))
            zh = json.loads(self.call("status", "--json", "--locale", "zh", code=6))
        self.assertIn("Reload", en.pop("hint"))
        self.assertIn("重新加载", zh.pop("hint"))
        self.assertEqual(en, zh)
        self.assertEqual(en["session"], "guest")
        for code in native._ERRORS:
            with self.subTest(code=code):
                with using("en"):
                    self.assertNotRegex(web._error_message(code), r"[\u4e00-\u9fff]")
                with using("zh"):
                    self.assertRegex(web._error_message(code), r"[\u4e00-\u9fff]")

    def test_archive_and_card_numbers_are_locale_independent(self):
        note = self.home.parent / "卡片.txt"
        note.write_text("Guest cards 规则", encoding="utf-8")
        self.call("add", "22", str(note), "--kind", "rules")
        for cmd in (("list", "22"), ("find", "22", "规则")):
            en = self.call(*cmd, "--json")
            self.assertEqual(self.call("--locale", "zh", *cmd, "--json"), en)
            self.assertIn("卡片.txt", en)
        table = self.home.parent / "cards.tsv"
        args = ("check-cards", str(table), "--range", "49", "50")
        for column in ("id", "牌号"):
            table.write_text(f"{column}\n49\n50\n", encoding="utf-8")
            self.assertEqual(self.call(*args, "--json"), self.call("--locale", "zh", *args, "--json"))
        table.write_text("id\t牌号\n5\t49\n8\t50\n")
        self.assertTrue(json.loads(self.call(*args, "--json"))["ok"])
        self.assertIn("Missing", self.call(*args, "--column", "id", code=3))

    def test_literal_options_and_localized_failures(self):
        with patch.object(cli, "browser", return_value=[]) as browser:
            self.call("search", "--", "--locale")
            self.assertIn("q=--locale", browser.call_args.args[1])
        en = self.call("find", "33", "guest", "--json", code=1)
        zh = self.call("find", "33", "guest", "--locale", "zh", "--json", code=1)
        self.assertNotRegex(json.loads(en)["error"], r"[\u4e00-\u9fff]")
        self.assertIn("本地", json.loads(zh)["error"])
        self.assertEqual(self.call("find", "33", "guest", "--json", code=1), en)
