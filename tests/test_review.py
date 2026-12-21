import json
import os
import struct
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import review


def blank_sheet():
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

    header = struct.pack(">IIBBBBB", 1200, 1068, 8, 0, 0, 0, 0)
    pixels = (b"\x00" + b"\xff" * 1200) * 1068
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


class ReviewTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        environment = patch.dict(os.environ, BGG_HOME=str(self.root / "资料库"))
        environment.start()
        self.addCleanup(environment.stop)
        self.game = 42
        self.records = {
            index: {
                "id": index,
                "category": "cards" if index <= 36 else "other",
                "sha256": f"{index:064x}",
                "archive_path": str(self.root / f"{index}.png"),
            }
            for index in range(38, 0, -1)
        }

    def worker(self, command, input, **kwargs):
        for sheet in json.loads(input):
            Path(sheet["output"]).write_bytes(blank_sheet())

    @patch("bggcli.review._command", return_value=["review"])
    @patch("bggcli.review.subprocess.run")
    def test_paginates_sorted_ids_and_renders_only_changed_sheet(self, run, _command):
        run.side_effect = self.worker
        with patch("bggcli.review.gallery.existing", return_value=self.records):
            first = review.sheets(self.game)
            self.assertEqual(first["count"], 38)
            self.assertEqual(len(first["pages"]), 2)
            batches = json.loads(run.call_args.kwargs["input"])
            self.assertEqual(
                [[photo["id"] for photo in batch["images"]] for batch in batches],
                [
                    list(range(1, 37)),
                    [37, 38],
                ],
            )
            self.assertEqual(batches[0]["images"][0]["category"], "卡牌")
            self.assertEqual(batches[1]["images"][0]["category"], "待分类")
            self.assertEqual(batches[0]["images"][0]["path"], self.records[1]["archive_path"])
            self.assertEqual(review.sheets(self.game), first)
            self.assertEqual(run.call_count, 1)

            self.records[38]["category"] = "components"
            changed = review.sheets(self.game)
            self.assertEqual(changed["pages"][0], first["pages"][0])
            self.assertNotEqual(changed["pages"][1], first["pages"][1])
            self.assertTrue(Path(first["pages"][1]).is_file())
            self.assertEqual(len(json.loads(run.call_args.kwargs["input"])), 1)
            self.assertEqual(run.call_count, 2)

            self.records[1]["sha256"] = "f" * 64
            newer = review.sheets(self.game)
            self.assertNotEqual(newer["pages"][0], changed["pages"][0])
            self.assertEqual(newer["pages"][1], changed["pages"][1])

    @patch("bggcli.review._command", return_value=["review"])
    @patch("bggcli.review.subprocess.run")
    def test_filters_category_and_keeps_absolute_paths(self, run, _command):
        run.side_effect = self.worker
        with patch("bggcli.review.gallery.existing", return_value=self.records):
            self.assertEqual(review.sheets(self.game, "box"), {"pages": [], "count": 0})
            run.assert_not_called()
            result = review.sheets(self.game, "other")

        self.assertEqual(result["count"], 2)
        (path,) = map(Path, result["pages"])
        self.assertTrue(path.is_absolute())
        self.assertEqual(path.parent, self.root / "资料库" / "games" / "42" / "images" / ".review")
        self.assertEqual(path.read_bytes(), blank_sheet())

    def test_validates_category(self):
        with self.assertRaisesRegex(ValueError, "分类"):
            review.sheets(self.game, "../outside")

    @patch("bggcli.review._command", return_value=["review"])
    @patch("bggcli.review.subprocess.run")
    def test_incomplete_png_never_enters_cache(self, run, _command):
        def incomplete(_command, input, **kwargs):
            for sheet in json.loads(input):
                Path(sheet["output"]).write_bytes(blank_sheet()[:100])

        run.side_effect = incomplete
        with patch("bggcli.review.gallery.existing", return_value=self.records):
            with self.assertRaisesRegex(ValueError, "生成不完整"):
                review.sheets(self.game, "other")
        directory = self.root / "资料库" / "games" / "42" / "images" / ".review"
        self.assertEqual(list(directory.glob("*.png")), [])

    def test_prefers_current_binary_and_falls_back_from_older_binary(self):
        source = self.root / "review.swift"
        source.touch()
        binary = self.root / "review"
        binary.touch(mode=0o700)
        os.utime(source, (200, 200))
        os.utime(binary, (100, 100))
        with (
            patch.object(review, "_SOURCE", source),
            patch.object(review, "_BINARY", binary),
            patch.object(review.sys, "platform", "darwin"),
            patch.object(review.shutil, "which", return_value="/usr/bin/swift"),
        ):
            self.assertEqual(review._command(), ["/usr/bin/swift", str(source)])
            os.utime(binary, (300, 300))
            self.assertEqual(review._command(), [str(binary)])
