"""清点本地卡牌表格中的编号。"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

from .i18n import tr

_DELIMITERS = {".csv": ",", ".tsv": "\t"}
_MAX_RANGE_SIZE = 100_000
_DECIMAL = re.compile(r"[+-]?\d+")


def audit(path: Path, column: str | None, first: int, last: int) -> dict:
    """检查首尾均包含的编号范围，异常行号为记录起始的物理行号。"""
    if type(first) is not int or type(last) is not int or not 1 <= last - first + 1 <= _MAX_RANGE_SIZE:
        raise ValueError(
            tr(
                f"The range must contain 1 to {_MAX_RANGE_SIZE:,} consecutive card numbers.",
                f"牌号范围须包含 1 至 {_MAX_RANGE_SIZE} 个连续整数。",
            )
        )
    delimiter = _DELIMITERS.get(path.suffix.lower())
    if delimiter is None:
        raise ValueError(
            tr("The card list must be a CSV or TSV file.", "清点文件须为 CSV 或 TSV 格式。")
        )

    counts: Counter[int] = Counter()
    invalid_rows = []
    rows = 0
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, delimiter=delimiter, strict=True)
            header = [name.strip() for name in next(reader, [])]
            # 表头与界面语言无关。两者并存时保留旧版的「牌号」列。
            if column is None:
                column = "牌号" if "牌号" in header else "id"
            column = column.strip()
            if not column or header.count(column) != 1:
                raise ValueError(
                    tr(
                        "The header must contain exactly one column with the requested name.",
                        "表头必须恰好包含一列指定的列名。",
                    )
                )
            index = header.index(column)
            # CSV 中的引号字段可以跨行。每次读取前记下下一条记录的起始行。
            line = reader.line_num + 1
            for row in reader:
                rows += 1
                number = _number(row[index]) if len(row) == len(header) else None
                if number is None:
                    invalid_rows.append(line)
                else:
                    counts[number] += 1
                line = reader.line_num + 1
    except UnicodeError:
        raise ValueError(
            tr("The card list must use UTF-8 encoding.", "清点文件需要使用 UTF-8 编码。")
        ) from None
    except csv.Error:
        raise ValueError(
            tr(
                "Could not parse the card list. Check the field quotes and delimiters.",
                "无法解析表格，请检查字段引号和分隔符。",
            )
        ) from None
    except OSError:
        raise ValueError(
            tr(
                "Check that the card list exists and is readable.",
                "无法读取清点文件，请检查文件是否存在且可读。",
            )
        ) from None

    missing = [number for number in range(first, last + 1) if number not in counts]
    duplicates = sorted(number for number, count in counts.items() if count > 1)
    unexpected = sorted(number for number in counts if number < first or number > last)
    return {
        "ok": not (missing or duplicates or unexpected or invalid_rows),
        "rows": rows,
        "missing": missing,
        "duplicates": duplicates,
        "unexpected": unexpected,
        "invalid_rows": invalid_rows,
    }


def _number(cell: str) -> int | None:
    value = cell.strip()
    if _DECIMAL.fullmatch(value) is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None
