import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import ocr


class OCRTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.binary = Path(temporary.name) / "ocr"
        patches = [
            patch.object(ocr, "_BINARY", self.binary),
            patch.object(ocr.sys, "platform", "darwin"),
            patch.object(ocr.shutil, "which", return_value="/usr/bin/swift"),
        ]
        for context in patches:
            context.start()
            self.addCleanup(context.stop)

    @patch("bggcli.ocr.subprocess.run")
    def test_only_blank_pdf_pages_are_processed_in_original_positions(self, run):
        original = ["正文\n", "", "Page three", " \n"]
        run.return_value = subprocess.CompletedProcess(
            [], 0, '["第二页", "Fourth page"]'.encode("utf-8")
        )

        path = Path("规则 测试.pdf")
        self.assertEqual(
            ocr.recognize(path, original), ["正文\n", "第二页", "Page three", "Fourth page"]
        )
        self.assertEqual(original, ["正文\n", "", "Page three", " \n"])
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), [1, 3])
        self.assertEqual(run.call_args.args[0][-1], str(path.absolute()))
        self.assertEqual(Path(run.call_args.args[0][1]).name, "ocr.swift")
        self.assertGreater(run.call_args.kwargs["timeout"], 0)

    @patch("bggcli.ocr.subprocess.run")
    def test_png_and_jpeg_use_precompiled_worker_when_available(self, run):
        self.binary.touch(mode=0o700)
        run.return_value = subprocess.CompletedProcess([], 0, b'["Image title"]')

        for suffix in (".png", ".JPG", ".jpeg"):
            with self.subTest(suffix=suffix):
                self.assertEqual(ocr.recognize(Path("fixture" + suffix), []), ["Image title"])
                self.assertEqual(run.call_args.args[0][0], str(self.binary))
                self.assertEqual(json.loads(run.call_args.kwargs["input"]), [0])

    @patch("bggcli.ocr.subprocess.run")
    def test_no_work_when_pdf_has_text_or_image_format_is_unsupported(self, run):
        self.assertEqual(ocr.recognize(Path("rules.pdf"), ["Rule text"]), ["Rule text"])
        self.assertEqual(ocr.recognize(Path("cover.webp"), []), [])
        self.assertEqual(ocr.recognize(Path("cover.png"), ["Existing OCR"]), ["Existing OCR"])
        run.assert_not_called()

    @patch("bggcli.ocr.sys.platform", "linux")
    def test_non_macos_reports_unavailability(self):
        with self.assertRaisesRegex(ValueError, "macOS Vision"):
            ocr.recognize(Path("fixture.pdf"), [""])

    @patch("bggcli.ocr.subprocess.run")
    def test_worker_errors_do_not_expose_command_output_or_file_path(self, run):
        run.side_effect = subprocess.CalledProcessError(1, ["private.pdf"], stderr=b"private OCR text")
        with self.assertRaisesRegex(ValueError, "^本地 OCR 无法识别此文件") as caught:
            ocr.recognize(Path("private.pdf"), [""])
        self.assertNotIn("private", str(caught.exception))

    @patch("bggcli.ocr.subprocess.run")
    def test_timeout_and_bad_worker_output_are_reported(self, run):
        run.side_effect = subprocess.TimeoutExpired(["ocr"], 1)
        with self.assertRaisesRegex(ValueError, "^本地 OCR 超时。$"):
            ocr.recognize(Path("fixture.pdf"), [""])
        run.side_effect = None
        run.return_value = subprocess.CompletedProcess([], 0, b"[]")
        with self.assertRaisesRegex(ValueError, "返回的页数或文本无效"):
            ocr.recognize(Path("fixture.pdf"), [""])
