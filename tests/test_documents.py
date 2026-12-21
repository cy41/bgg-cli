import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli.documents import extract, matches


class ExtractTests(TestCase):
    def test_utf8_formats_are_single_pages(self):
        with TemporaryDirectory() as directory:
            for suffix in (".CSV", ".tsv", ".txt", ".md"):
                with self.subTest(suffix=suffix):
                    path = Path(directory) / ("文件" + suffix)
                    path.write_bytes("\ufeff物件\t数量\r\n牌\t2".encode("utf-8"))
                    self.assertEqual(extract(path), ["物件\t数量\n牌\t2"])

    def test_unsupported_format_returns_no_pages(self):
        self.assertEqual(extract(Path("扫描.png")), [])

    def test_invalid_utf8_has_safe_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "private.txt"
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(ValueError, "^文档需要使用 UTF-8 编码。$"):
                extract(path)

    @patch("bggcli.documents.sys.platform", "linux")
    @patch("bggcli.documents.shutil.which", return_value="/bin/pdftotext")
    @patch("bggcli.documents.subprocess.run")
    def test_poppler_preserves_empty_pages(self, run, _which):
        run.return_value = subprocess.CompletedProcess([], 0, "\f第二页\f\f".encode("utf-8"))
        self.assertEqual(extract(Path("文档.pdf")), ["", "第二页", ""])

    @patch("bggcli.documents.sys.platform", "darwin")
    @patch("bggcli.documents.shutil.which", side_effect=lambda name: "/bin/" + name)
    @patch("bggcli.documents.subprocess.run")
    def test_swift_fallback_preserves_empty_pages(self, run, _which):
        run.side_effect = [
            subprocess.CalledProcessError(1, ["pdftotext"]),
            subprocess.CompletedProcess([], 0, '["", "第二页", ""]'.encode("utf-8")),
        ]
        self.assertEqual(extract(Path("文档.pdf")), ["", "第二页", ""])
        swift_command = run.call_args.args[0]
        self.assertEqual(swift_command[0], "/bin/swift")
        self.assertEqual(Path(swift_command[1]).name, "pages.swift")

    @patch("bggcli.documents.sys.platform", "linux")
    @patch("bggcli.documents.shutil.which", return_value="/bin/pdftotext")
    @patch("bggcli.documents.subprocess.run")
    def test_pdf_error_omits_backend_details(self, run, _which):
        run.side_effect = subprocess.CalledProcessError(1, ["pdftotext"], stderr=b"private")
        with self.assertRaisesRegex(ValueError, "^无法读取 PDF") as caught:
            extract(Path("private.pdf"))
        self.assertNotIn("private", str(caught.exception))


class MatchTests(TestCase):
    def test_matches_cjk_ligatures_and_line_breaks_at_original_page(self):
        pages = ["", "列车\n 规则 Oﬃcial\r\n  SeTup", "列车"]
        self.assertEqual(
            matches(pages, "列车规则 official setup"),
            [{"page": 2, "snippet": "列车规则 Official SeTup"}],
        )

    def test_matches_accents_case_folding_and_wrap_hyphens(self):
        pages = ["Vorbe-\nreitung der Straße, cafe\u0301 und [X]"]
        self.assertEqual(
            matches(pages, "VORBEREITUNG DER STRASSE, CAFÉ UND [x]"),
            [{"page": 1, "snippet": "Vorbereitung der Straße, café und [X]"}],
        )

    def test_matches_multiple_hits_on_one_page_under_limit(self):
        pages = ["a" * 200 + "玩家" + "b" * 200 + "玩家" + "c" * 200, "玩家"]
        results = matches(pages, "玩家", limit=2)
        self.assertEqual([hit["page"] for hit in results], [1, 1])
        self.assertTrue(all("玩家" in hit["snippet"] for hit in results))
        self.assertTrue(all(len(hit["snippet"]) <= 142 for hit in results))
        self.assertTrue(
            all(hit["snippet"].startswith("…") and hit["snippet"].endswith("…") for hit in results)
        )

    def test_empty_query_or_nonpositive_limit(self):
        self.assertEqual(matches(["推理"], " \n\t"), [])
        self.assertEqual(matches(["推理"], "推理", limit=0), [])
