import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import library


class LibraryTests(TestCase):
    game = 42

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "资料库"
        environment = patch.dict(os.environ, BGG_HOME=str(self.home))
        environment.start()
        self.addCleanup(environment.stop)

    def stage(self, filename: str, content: bytes) -> Path:
        path = self.root / filename
        path.write_bytes(content)
        return path

    def test_identical_content_keeps_one_copy_and_each_distinct_source(self):
        first = self.stage("规则.txt", b"Game rules")
        second = self.stage("rules-copy.txt", b"Game rules")
        original = {"title": "Rules", "url": "https://example.invalid/original"}
        mirror = {"title": "Rules copy", "url": "https://example.invalid/mirror"}

        added = library.archive(self.game, first, first.name, original)
        duplicate = library.archive(self.game, second, second.name, mirror)
        again = library.archive(self.game, first, first.name, original)

        self.assertFalse(added["duplicate"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["sha256"], added["sha256"])
        self.assertEqual(duplicate["path"], added["path"])
        self.assertEqual(again["sources"], [original, mirror])
        self.assertEqual(Path(added["path"]).read_bytes(), first.read_bytes())
        self.assertEqual([item["sources"] for item in library.entries(self.game)], [[original, mirror]])

    def test_different_content_preserves_versions_with_same_name(self):
        first = self.stage("old.txt", b"First edition")
        second = self.stage("new.txt", b"Second edition")
        version_one = {"title": "Rules", "version": "1.0"}
        version_two = {"title": "Rules", "version": "2.0"}
        name = "规则.txt"

        one = library.archive(self.game, first, name, version_one)
        two = library.archive(self.game, second, name, version_two)

        self.assertFalse(two["duplicate"])
        self.assertNotEqual(one["sha256"], two["sha256"])
        records = {item["sha256"]: item for item in library.entries(self.game)}
        self.assertEqual(set(records), {one["sha256"], two["sha256"]})
        for result, source, content in ((one, version_one, first), (two, version_two, second)):
            record = records[result["sha256"]]
            self.assertEqual(record["name"], name)
            self.assertEqual(record["sources"], [source])
            self.assertEqual(Path(record["path"]).read_bytes(), content.read_bytes())

    def test_find_checks_changed_file_even_after_indexing(self):
        path = self.stage("rules.txt", "游戏规则\nSetup reference".encode("utf-8"))
        source = {"title": "Game rules", "version": "1.0"}
        added = library.archive(self.game, path, path.name, source)
        result = library.find(self.game, "setup", kind="rules")

        self.assertEqual(result["files"], 1)
        self.assertEqual(result["skipped"], [])
        self.assertEqual(len(result["hits"]), 1)
        hit = result["hits"][0]
        self.assertEqual(hit["page"], 1)
        self.assertEqual(hit["sources"], [source])
        self.assertEqual(hit["sha256"], added["sha256"])
        self.assertIn("Setup reference", hit["snippet"])

        stored = Path(added["path"])
        stored.write_text("游戏规则\nClose reference", encoding="utf-8")
        result = library.find(self.game, "setup", kind="rules")
        self.assertEqual(result["hits"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["name"], path.name)
        self.assertIn("文件已变化", result["skipped"][0]["reason"])

    def test_rejects_html_even_when_named_like_text_or_pdf(self):
        html = "<!doctype html><title>登录</title>".encode("utf-8")
        for name, data in (
            ("rules.pdf", html),
            ("rules.txt", html),
            ("rules.txt", b"\xef\xbb\xbf" + html),
        ):
            with self.subTest(filename=name, bom=data != html):
                path = self.stage(name, data)
                with self.assertRaisesRegex(ValueError, "网页"):
                    library.archive(self.game, path, name, {"title": "Rules"})
        self.assertEqual(list(library.entries(self.game)), [])

    def test_rejects_invalid_and_truncated_pdf(self):
        name = "rules.pdf"
        for data in (b"plain text", b"%PDF-1.7\nIncomplete data"):
            with self.subTest(data=data):
                path = self.stage(name, data)
                with self.assertRaises(ValueError):
                    library.archive(self.game, path, name, {"title": "Rules"})
        self.assertEqual(list(library.entries(self.game)), [])

    def test_rejects_unwanted_format(self):
        path = self.stage("rules.command", b"unsupported content")
        with self.assertRaisesRegex(ValueError, "不支持此格式"):
            library.archive(self.game, path, path.name, {"title": "Rules"})
        self.assertEqual(list(library.entries(self.game)), [])

    def test_unsafe_filename_is_normalized_within_game_directory(self):
        path = self.stage("input.txt", b"Rule text")
        result = library.archive(self.game, path, r"\folder/subfolder\规则? v1.txt", {"title": "Rules"})
        stored = Path(result["path"])

        self.assertEqual(result["name"], "规则_ v1.txt")
        self.assertEqual(
            stored, self.home / "games" / str(self.game) / result["sha256"] / result["name"]
        )
        self.assertEqual(stored.read_bytes(), path.read_bytes())

    @patch("bggcli.ocr.recognize", return_value=["Card 7", "Card 8"])
    @patch("bggcli.library.documents.extract", return_value=["Card 7", ""])
    def test_ocr_label_and_opt_in_cache(self, extract, recognize):
        path = self.stage("mixed.pdf", b"%PDF-1.5\n%%EOF")
        library.archive(self.game, path, path.name, {"title": "cards"})
        original = library.find(self.game, "Card")
        self.assertEqual([x["page"] for x in original["hits"]], [1])
        for _ in range(2):
            hits = library.find(self.game, "Card", use_ocr=True)["hits"]
            self.assertEqual([(x["page"], x["ocr"]) for x in hits], [(1, False), (2, True)])
        recognize.assert_called_once()
        self.assertEqual(library.find(self.game, "Card"), original)
