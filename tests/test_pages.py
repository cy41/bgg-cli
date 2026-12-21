from unittest import TestCase

from bggcli import pages

_GAME_ID = 812345
_GAME_NAME = "Synthetic Workshop Fixture"
_GAME_PATH = f"/boardgame/{_GAME_ID}/synthetic-workshop-fixture"
_FILE_PATH = "/filepage/845601/fixture-manual"
_OTHER_GAME = "/boardgame/812349/unrelated-fixture"


def row(text, path="", role="StaticText"):
    return {"text": text, "path": path, "role": role, "depth": 1}


def link(text, path):
    return row(text, path, "Link")


def heading(text):
    return row(text, role="Heading")


def game_rows():
    return [
        heading("Recommendations"),
        link("Unrelated Fixture", _OTHER_GAME),
        heading(f"{_GAME_NAME} (2023)"),
        link(_GAME_NAME, _GAME_PATH),
    ]


class SearchTests(TestCase):
    def test_search_uses_result_table_titles_and_ignores_recommendations(self):
        expansion = "/boardgameexpansion/812346/synthetic-workshop-fixture-expansion"
        results = pages.search(
            [
                link("Unrelated Fixture Recommendation", _OTHER_GAME),
                row("Thumbnail image", role="Image"),
                link(_GAME_NAME, _GAME_PATH),
                row("(2023)"),
                link(_GAME_NAME, _GAME_PATH),
                link("Synthetic Expansion Fixture", expansion),
                row("(2025)"),
            ]
        )
        self.assertEqual(
            results,
            [
                {
                    "id": _GAME_ID,
                    "name": _GAME_NAME,
                    "year": 2023,
                    "type": "boardgame",
                    "url": pages.SITE + _GAME_PATH,
                },
                {
                    "id": 812346,
                    "name": "Synthetic Expansion Fixture",
                    "year": 2025,
                    "type": "boardgameexpansion",
                    "url": pages.SITE + expansion,
                },
            ],
        )

    def test_thumbnail_link_does_not_replace_title_or_year(self):
        results = pages.search(
            [
                link("Unrelated Fixture Recommendation", _OTHER_GAME),
                link("Thumbnail image", _GAME_PATH),
                link(_GAME_NAME, _GAME_PATH),
                row("(2023)"),
            ]
        )
        self.assertEqual(
            [(item["id"], item["name"], item["year"]) for item in results],
            [
                (_GAME_ID, _GAME_NAME, 2023),
            ],
        )


class FileTests(TestCase):
    def test_file_uses_breadcrumb_and_preserves_exact_versions_and_attachment_indices(self):
        title = "Synthetic Rules, v2.3 (Revised Printing)"
        result = pages.file(
            {
                "page": _FILE_PATH,
                "state": "signed_in",
                "rows": [
                    heading("Recommendations"),
                    link("Unrelated Fixture", _OTHER_GAME),
                    link(_GAME_NAME, _GAME_PATH),
                    link("Files", _GAME_PATH + "/files"),
                    heading(title),
                    row("Language:"),
                    row("English"),
                    row("Jan 12, 2024"),
                    row("2.4 MiB"),
                    link("Fixture Manual v2.3 PDF", "attachment"),
                    row("v2.3, revised printing"),
                    row("Feb 3, 2025"),
                    row("540 KiB"),
                    link("Fixture Aid v1.2 PDF", "attachment"),
                    row("v1.2, corrected icons"),
                ],
            }
        )
        self.assertEqual(
            result,
            {
                "game_id": _GAME_ID,
                "game": _GAME_NAME,
                "title": title,
                "language": "English",
                "url": pages.SITE + _FILE_PATH,
                "attachments": [
                    {
                        "index": 1,
                        "name": "Fixture Manual v2.3.pdf",
                        "label": "Fixture Manual v2.3 PDF",
                        "date": "Jan 12, 2024",
                        "details": "v2.3, revised printing",
                    },
                    {
                        "index": 2,
                        "name": "Fixture Aid v1.2.pdf",
                        "label": "Fixture Aid v1.2 PDF",
                        "date": "Feb 3, 2025",
                        "details": "v1.2, corrected icons",
                    },
                ],
            },
        )

    def test_file_rejects_game_link_that_does_not_match_files_breadcrumb(self):
        self.assertIsNone(
            pages.file(
                {
                    "page": _FILE_PATH,
                    "state": "signed_in",
                    "rows": [
                        link("Unrelated Fixture", _OTHER_GAME),
                        link("Files", _GAME_PATH + "/files"),
                        heading("Synthetic Rules, v2.3"),
                        link("Fixture Manual v2.3 PDF", "attachment"),
                    ],
                }
            )
        )

    def test_files_preserves_title_language_date_and_next_page_link(self):
        list_path = f"/files/thing/{_GAME_ID}"
        aid_path = "/filepage/845602/fixture-aid"
        rows = [
            link("Unrelated Fixture", _OTHER_GAME),
            link("Previous", list_path + "?page=1"),
            link("Fixture Manual v2.3", _FILE_PATH),
            row("42 downloads"),
            row("·"),
            row("English"),
            row("·"),
            row("Jan 12, 2024"),
            link("Fixture Aid v1.2", aid_path),
            row("10 downloads"),
            row("·"),
            row("Chinese"),
            row("Simplified"),
            row("·"),
            row("Feb 3, 2025"),
        ]
        result = pages.files(rows + [link("Next", list_path + "?page=3")])
        self.assertEqual(
            result,
            {
                "items": [
                    {
                        "id": 845601,
                        "url": pages.SITE + _FILE_PATH,
                        "title": "Fixture Manual v2.3",
                        "language": "English",
                        "date": "Jan 12, 2024",
                    },
                    {
                        "id": 845602,
                        "url": pages.SITE + aid_path,
                        "title": "Fixture Aid v1.2",
                        "language": "Chinese Simplified",
                        "date": "Feb 3, 2025",
                    },
                ],
                "next": pages.SITE + list_path + "?page=3",
            },
        )
        self.assertIsNone(pages.files(rows)["next"])

    def test_files_does_not_inherit_language_or_date_from_next_item(self):
        results = pages.files(
            [
                link("Fixture Manual v2.3", _FILE_PATH),
                link("Fixture Aid v1.2", "/filepage/845602/fixture-aid"),
                row("·"),
                row("French"),
                row("·"),
                row("Feb 3, 2025"),
            ]
        )["items"]
        self.assertEqual(
            [(item["language"], item["date"]) for item in results],
            [
                ("", ""),
                ("French", "Feb 3, 2025"),
            ],
        )


class GameTests(TestCase):
    def test_game_keeps_canonical_link_and_deduplicates_metadata_links(self):
        mechanic = link("Modular Board", "/boardgamemechanic/8001/modular-board")
        result = pages.game(
            game_rows()
            + [
                heading("Number of Players"),
                row("1"),
                row("–"),
                row("4"),
                row("Players"),
                heading("Play Time"),
                row("30"),
                row("–"),
                row("60"),
                row("Minutes"),
                mechanic,
                mechanic,
                link("Fixture Category", "/boardgamecategory/8002/fixture-category"),
                link("Fixture Design Group", "/boardgamedesigner/8003/fixture-design-group"),
                link("Fixture Press", "/boardgamepublisher/8004/fixture-press"),
            ],
            _GAME_ID,
            "game",
        )
        self.assertEqual(
            result,
            {
                "name": _GAME_NAME,
                "id": _GAME_ID,
                "url": pages.SITE + _GAME_PATH,
                "year": 2023,
                "players": "1–4",
                "playtime": "30–60",
                "mechanics": ["Modular Board"],
                "categories": ["Fixture Category"],
                "designers": ["Fixture Design Group"],
                "publishers": ["Fixture Press"],
            },
        )

    def test_components_are_collected_only_from_component_sections(self):
        result = pages.game(
            game_rows()
            + [
                row("Game description"),
                heading("Components"),
                row("12 wood tokens"),
                row("12 wood tokens"),
                row("4 player boards"),
                heading("Online Play"),
                row("A related online title"),
                heading("Detailed Components:"),
                row("1 stitched rulebook"),
                row("Honors"),
                row("Fixture recognition"),
            ],
            _GAME_ID,
            "components",
        )
        self.assertEqual(
            result,
            {
                "name": _GAME_NAME,
                "id": _GAME_ID,
                "url": pages.SITE + _GAME_PATH,
                "source": "BoardGameGeek Community Wiki",
                "components": ["12 wood tokens", "4 player boards", "1 stitched rulebook"],
            },
        )
