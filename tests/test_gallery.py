import json
import os
import struct
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import quote

from bggcli import gallery, library


def png(pixel=128):
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes([0, pixel])))
        + chunk(b"IEND", b"")
    )


class GalleryTests(TestCase):
    game = 42

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        environment = patch.dict(os.environ, BGG_HOME=str(self.root / "资料库"))
        environment.start()
        self.addCleanup(environment.stop)
        self.image_root = library.directory(self.game) / "images"
        self.fixture = self.root / "image.png"
        self.fixture.write_bytes(png())

    def image(self, image_id=101, title="Card Reference Fixture"):
        return {
            "id": image_id,
            "title": title,
            "url": f"https://boardgamegeek.com/image/{image_id}/fixture",
            "width": 1,
            "height": 1,
            "author": "Fixture Group",
            "tags": ["卡牌", "front"],
            "rights": "© Fixture Group. All rights reserved.",
        }

    def test_classifies_distinct_caption_cues(self):
        for title, code in (
            ("Foam inserts for cards", "storage"),
            ("Promotional poster", "extras"),
            ("Mugshot", "other"),
            ("Cards and deck", "cards"),
            ("Individual player boards", "boards"),
            ("配件与骰子", "components"),
            ("Box cover", "box"),
            ("Game in progress", "play"),
            ("Player aid reference card", "aids"),
            ("Board game illustration", "other"),
        ):
            with self.subTest(title=title):
                self.assertEqual(gallery.classify(title), code)

    def test_save_uses_tags_only_when_title_has_no_category(self):
        tagged = dict(self.image(101, "Fixture Snapshot"), tags=["miscellaneous", "play"])
        titled = dict(self.image(102, "Fixture Player Boards"), tags=["play"])
        self.assertEqual(gallery.save(self.game, self.fixture, tagged)["category"], "play")
        self.assertEqual(gallery.save(self.game, self.fixture, titled)["category"], "boards")

    def test_save_only_writes_one_record_and_deduplicates_original_content(self):
        original = gallery.save(self.game, self.fixture, self.image())
        second = gallery.save(self.game, self.fixture, self.image(102, "Dice tokens"))

        self.assertFalse(original["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(original["archive_path"], second["archive_path"])
        self.assertNotEqual(original["path"], second["path"])
        self.assertEqual(Path(original["path"]).parent, self.image_root / "卡牌")
        self.assertEqual(Path(second["path"]).parent, self.image_root / "配件")
        self.assertEqual(set(gallery.existing(self.game)), {101, 102})
        self.assertFalse((self.image_root / "index.html").exists())
        self.assertFalse((self.image_root / "manifest.json").exists())
        (archive,) = library.entries(self.game)
        self.assertEqual(archive["kind"], "image")
        self.assertEqual([source["image_id"] for source in archive["sources"]], [101, 102])
        self.assertTrue(all(source["type"] == "bgg-image" for source in archive["sources"]))
        self.assertEqual(archive["sources"][0]["rights"], self.image()["rights"])

    def test_manifest_keeps_both_sources_when_the_file_hash_is_identical(self):
        gallery.save(self.game, self.fixture, self.image(101))
        gallery.save(self.game, self.fixture, self.image(102))
        gallery.recategorize(self.game, 101, "cards")
        result = gallery.build(self.game)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["unique_count"], 1)
        self.assertEqual(result["duplicate_groups"], [[101, 102]])
        self.assertEqual(result["reviewed"], 1)
        self.assertEqual(json.loads(Path(result["manifest"]).read_text())["unique_count"], 1)

    def test_resume_detects_changes_and_repairs_without_overwriting_user_copy(self):
        first = gallery.save(self.game, self.fixture, self.image())
        edited = Path(first["path"])
        archive = Path(first["archive_path"])
        self.assertNotEqual(edited.stat().st_ino, archive.stat().st_ino)
        edited.write_bytes(b"user changes")
        self.assertEqual(archive.read_bytes(), self.fixture.read_bytes())
        self.assertEqual(gallery.existing(self.game), {})
        damaged = gallery.build(self.game)
        self.assertEqual(damaged["count"], 0)
        self.assertEqual(damaged["invalid"], [101])

        repaired = gallery.save(self.game, self.fixture, self.image())
        self.assertTrue(repaired["duplicate"])
        self.assertNotEqual(first["path"], repaired["path"])
        self.assertEqual(edited.read_bytes(), b"user changes")
        self.assertEqual(gallery.existing(self.game)[101]["path"], repaired["path"])

        archive.write_bytes(b"archive damaged")
        self.assertEqual(gallery.existing(self.game), {})
        self.assertEqual(gallery.build(self.game)["invalid"], [101])
        with self.assertRaisesRegex(ValueError, "原图归档"):
            gallery.recategorize(self.game, 101, "other")
        gallery.save(self.game, self.fixture, self.image())
        self.assertEqual(archive.read_bytes(), self.fixture.read_bytes())
        self.assertIn(101, gallery.existing(self.game))

    def test_recategorize_preserves_original_and_persists_on_repeat_save(self):
        first = gallery.save(self.game, self.fixture, self.image())
        result = gallery.recategorize(self.game, 101, "aids")

        self.assertEqual(Path(result["path"]).parent, self.image_root / "规则速查")
        self.assertFalse(Path(first["path"]).exists())
        self.assertEqual(result["archive_path"], first["archive_path"])
        self.assertEqual(Path(result["path"]).read_bytes(), self.fixture.read_bytes())
        self.assertEqual(gallery.save(self.game, self.fixture, self.image())["category"], "aids")

    def test_build_uses_relative_local_images_and_escapes_caption(self):
        title = 'Fixture <img src="fake"> & caption'
        image = self.image(101, title)
        stored = gallery.save(self.game, self.fixture, image, "box")
        summary = gallery.build(self.game)
        index = Path(summary["index"])
        manifest_path = Path(summary["manifest"])
        manifest = json.loads(manifest_path.read_text("utf-8"))
        (row,) = manifest["images"]
        html = index.read_text("utf-8")

        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["invalid"], [])
        self.assertEqual(summary["counts"]["box"], 1)
        self.assertEqual(manifest["counts"], summary["counts"])
        self.assertEqual(row["title"], title)
        self.assertEqual(row["url"], image["url"])
        self.assertEqual(row["rights"], image["rights"])
        self.assertEqual(row["tags"], image["tags"])
        self.assertEqual(index.parent / row["path"], Path(stored["path"]))
        self.assertIn(f'src="{quote(row["path"])}"', html)
        self.assertIn('data-category="box"', html)
        self.assertIn("Fixture &lt;img src=&quot;fake&quot;&gt; &amp; caption", html)
        self.assertNotIn('<img src="fake">', html)
        self.assertNotIn('src="https://', html)

    def test_rejects_invalid_identifiers_unsafe_urls_and_format(self):
        for image in (
            dict(self.image(), url="javascript:alert(1)"),
            dict(self.image(), url=self.image(102)["url"]),
            dict(self.image(), width=0),
        ):
            with self.assertRaisesRegex(ValueError, "原图资料"):
                gallery.save(self.game, self.fixture, image)
        with self.assertRaisesRegex(ValueError, "分类"):
            gallery.save(self.game, self.fixture, self.image(), "../escape")
        with self.assertRaisesRegex(ValueError, "仅支持"):
            gallery.save(self.game, self.fixture.with_suffix(".svg"), self.image())
        self.assertEqual(gallery.existing(self.game), {})

    def test_rejects_symlinked_category_directory(self):
        self.image_root.mkdir(parents=True)
        outside = self.root / "other"
        outside.mkdir()
        (self.image_root / "卡牌").symlink_to(outside, target_is_directory=True)

        with self.assertRaisesRegex(ValueError, "符号链接"):
            gallery.save(self.game, self.fixture, self.image())
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(gallery.existing(self.game), {})
