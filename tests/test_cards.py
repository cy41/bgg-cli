from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bggcli.cards import audit


class AuditTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def write(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def test_complete_tsv_with_bom_and_unordered_records(self):
        path = self.write("牌表.TSV", "\ufeff牌号\t名称\r\n 51\t丙\r\n49\t甲\r\n５０\t乙\r\n")
        self.assertEqual(
            audit(path, "牌号", 49, 51),
            {
                "ok": True,
                "rows": 3,
                "missing": [],
                "duplicates": [],
                "unexpected": [],
                "invalid_rows": [],
            },
        )

    def test_reports_all_issues_and_physical_line_numbers(self):
        path = self.write(
            "cards.csv",
            '名称,牌号\n"跨\n行",049\n甲,49\n乙,105\n丙,  \n短行\n丁,53\n戊,53\n己,4_9\n',
        )
        self.assertEqual(
            audit(path, "牌号", 49, 52),
            {
                "ok": False,
                "rows": 8,
                "missing": [50, 51, 52],
                "duplicates": [49, 53],
                "unexpected": [53, 105],
                "invalid_rows": [6, 7, 10],
            },
        )

    def test_invalid_multiline_record_uses_starting_line(self):
        path = self.write("cards.csv", '名称,牌号\n甲,49\n"跨\n行",编号\n乙,50\n')
        self.assertEqual(audit(path, "牌号", 49, 50)["invalid_rows"], [3])

    def test_empty_table_with_header_lists_missing_numbers(self):
        path = self.write("cards.csv", "牌号\n")
        self.assertEqual(audit(path, "牌号", 49, 49)["missing"], [49])

    def test_rejects_missing_or_duplicate_header(self):
        for header in ("", "编号,名称\n", "牌号,名称, 牌号\n"):
            with self.subTest(header=header):
                path = self.write("cards.csv", header)
                with self.assertRaisesRegex(ValueError, "表头"):
                    audit(path, "牌号", 49, 50)

    def test_rejects_invalid_or_oversized_range(self):
        path = self.write("cards.csv", "牌号\n")
        for first, last in ((50, 49), (1, 100_001), (True, 50), (49, 50.5)):
            with self.subTest(first=first, last=last):
                with self.assertRaisesRegex(ValueError, "牌号范围"):
                    audit(path, "牌号", first, last)

    def test_reports_bad_file_encoding_and_quoting(self):
        path = self.directory / "cards.csv"
        with self.assertRaisesRegex(ValueError, "无法读取"):
            audit(path, "牌号", 49, 50)
        path.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            audit(path, "牌号", 49, 50)
        path = self.write("cards.csv", '牌号\n"49\n')
        with self.assertRaisesRegex(ValueError, "无法解析"):
            audit(path, "牌号", 49, 50)
