from unittest import TestCase

from bggcli import pages

_GAME_ID = 814200
_GAME_PATH = f"/boardgame/{_GAME_ID}/fixture-game"
_OTHER_GAME = "/boardgameexpansion/814201/fixture-expansion"
_IMAGE_ID = 824001
_IMAGE_PATH = f"/image/{_IMAGE_ID}/fixture-photo"
_PREVIOUS_PATH = "/image/824000/previous-fixture"
_NEXT_PATH = "/image/824002/next-fixture"
_ORIGINAL = "https://example.invalid/original-fixture"


def row(text, path="", role="StaticText"):
    return {"text": text, "path": path, "role": role, "depth": 1}


def link(text, path):
    return row(text, path, "Link")


def heading(text):
    return row(text, role="Heading")


def picture_view(game_path=_GAME_PATH, displayed_id=_IMAGE_ID):
    return {
        "page": _IMAGE_PATH,
        "state": "signed_in",
        "original": _ORIGINAL,
        "rows": [
            link("Recently viewed fixture", _GAME_PATH),
            link("Fixture game", game_path),
            link("Images", game_path + "/images"),
            link("Previous Image", _PREVIOUS_PATH),
            link("Next Image", _NEXT_PATH),
            row("Fixture card fronts", role="Image"),
            heading("Image Caption"),
            row(f"ID: {displayed_id}"),
            link("@fixture", "author"),
            link("original (1,500 x 2,000)", "original"),
            row("© Fixture Group"),
            heading("Community Tags"),
            link("Cards", "tag"),
            link("Components", "tag"),
            link("Related Image", "/image/824003/related-fixture"),
        ],
    }


def gallery_rows(first, end, total, separator="‐", total_label="of"):
    rows = [
        link("Recently viewed image", "/image/830001/unrelated-fixture"),
        heading("Images"),
        row("Showing"),
        row(f"{first:,}"),
        row(separator),
        row(f"{end:,}"),
        row(total_label),
        row(f"{total:,}"),
    ]
    for slot in range(first, end + 1):
        image_path = f"/image/{840000 + slot}"
        rows.extend(
            [
                link("", image_path),
                link(f"Fixture photo {slot}", image_path + "/fixture-photo"),
                link("Comments", image_path + "/fixture-photo"),
            ]
        )
    return rows


class PictureTests(TestCase):
    def test_reads_original_dimensions_metadata_and_adjacent_links(self):
        self.assertEqual(
            pages.picture(picture_view(), _GAME_ID, _IMAGE_ID),
            (
                {
                    "id": _IMAGE_ID,
                    "url": pages.SITE + _IMAGE_PATH,
                    "width": 1500,
                    "height": 2000,
                    "title": "Fixture card fronts",
                    "author": "@fixture",
                    "rights": "© Fixture Group",
                    "tags": ["Cards", "Components"],
                },
                _ORIGINAL,
                [pages.SITE + _PREVIOUS_PATH, pages.SITE + _NEXT_PATH],
            ),
        )

    def test_checks_both_the_page_path_and_the_displayed_image_id(self):
        cases = {
            "wrong page path": dict(picture_view(), page=_NEXT_PATH),
            "stale displayed ID": picture_view(displayed_id=824002),
        }
        for case, view in cases.items():
            with self.subTest(case=case):
                self.assertIsNone(pages.picture(view, _GAME_ID, _IMAGE_ID))

    def test_checks_the_breadcrumb_game_even_when_recents_include_the_target(self):
        with self.assertRaisesRegex(ValueError, "图片所属游戏与指定游戏不符"):
            pages.picture(picture_view(game_path=_OTHER_GAME), _GAME_ID, _IMAGE_ID)

    def test_waits_when_breadcrumb_or_original_download_item_is_missing(self):
        cases = {
            "missing breadcrumb": _GAME_PATH + "/images",
            "missing original menu item": "original",
        }
        for case, missing_path in cases.items():
            with self.subTest(case=case):
                view = picture_view()
                view["rows"] = [item for item in view["rows"] if item["path"] != missing_path]
                self.assertIsNone(pages.picture(view, _GAME_ID, _IMAGE_ID))

    def test_waits_when_original_link_is_unavailable(self):
        view = picture_view()
        del view["original"]
        self.assertIsNone(pages.picture(view, _GAME_ID, _IMAGE_ID))

    def test_rejects_malformed_or_zero_original_dimensions(self):
        for label in ("original (, x 2,000)", "original (1,500 x 0)", "original (0 x 2,000)"):
            with self.subTest(label=label):
                view = picture_view()
                original = next(item for item in view["rows"] if item["path"] == "original")
                original["text"] = label
                self.assertIsNone(pages.picture(view, _GAME_ID, _IMAGE_ID))


class GalleryTests(TestCase):
    def test_deduplicates_three_links_per_image_and_keeps_titles_in_order(self):
        self.assertEqual(
            pages.gallery(gallery_rows(1, 2, 2), _GAME_ID, 1),
            {
                "id": _GAME_ID,
                "images": [
                    {
                        "id": 840001,
                        "url": pages.SITE + "/image/840001/fixture-photo",
                        "title": "Fixture photo 1",
                    },
                    {
                        "id": 840002,
                        "url": pages.SITE + "/image/840002/fixture-photo",
                        "title": "Fixture photo 2",
                    },
                ],
                "total": 2,
                "page": 1,
                "next": None,
            },
        )

    def test_reports_next_page_and_stops_at_last_page(self):
        first_page = pages.gallery(gallery_rows(1, 36, 38), _GAME_ID, 1)
        last_page = pages.gallery(gallery_rows(37, 38, 38), _GAME_ID, 2)

        self.assertEqual(len(first_page["images"]), 36)
        self.assertEqual(first_page["next"], 2)
        self.assertEqual([image["id"] for image in last_page["images"]], [840037, 840038])
        self.assertEqual(last_page["total"], 38)
        self.assertEqual(last_page["page"], 2)
        self.assertIsNone(last_page["next"])

    def test_accepts_grouped_page_counters(self):
        page = pages.gallery(gallery_rows(1045, 1046, 1046), _GAME_ID, 30)
        self.assertEqual([image["id"] for image in page["images"]], [841045, 841046])
        self.assertEqual(page["total"], 1046)
        self.assertIsNone(page["next"])

    def test_accepts_gallery_range_separator_variants(self):
        for separator in ("‐", "-", "–", "to"):
            with self.subTest(separator=separator):
                page = pages.gallery(gallery_rows(1, 2, 2, separator=separator), _GAME_ID, 1)
                self.assertEqual(len(page["images"]), 2)

    def test_rejects_stale_page_and_wrong_card_count(self):
        loaded = gallery_rows(37, 38, 38)
        cases = {
            "old page": gallery_rows(1, 36, 38),
            "only one of two cards loaded": loaded[:-3],
            "extra image link": loaded + [link("Other fixture", "/image/830002/other-fixture")],
            "end exceeds total": gallery_rows(37, 39, 38),
        }
        for case, rows in cases.items():
            with self.subTest(case=case):
                self.assertIsNone(pages.gallery(rows, _GAME_ID, 2))

    def test_rejects_counters_that_would_skip_part_of_a_page(self):
        self.assertIsNone(pages.gallery(gallery_rows(1, 2, 37), _GAME_ID, 1))
        self.assertIsNone(pages.gallery(gallery_rows(1, 37, 38), _GAME_ID, 1))

    def test_rejects_counters_with_unrelated_separator_text(self):
        self.assertIsNone(pages.gallery(gallery_rows(1, 2, 2, separator="and"), _GAME_ID, 1))
        self.assertIsNone(pages.gallery(gallery_rows(1, 2, 2, total_label="by"), _GAME_ID, 1))

    def test_waits_when_gallery_heading_or_counter_is_missing(self):
        rows = gallery_rows(1, 1, 1)
        self.assertIsNone(pages.gallery(rows[:1] + rows[2:], _GAME_ID, 1))
        self.assertIsNone(pages.gallery(rows[:2] + rows[8:], _GAME_ID, 1))
