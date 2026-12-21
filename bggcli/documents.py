"""读取本地文档，按原始页码搜索文本。"""

import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

from .i18n import tr

_TEXT_SUFFIXES = {".csv", ".tsv", ".txt", ".md", ".markdown"}
_LINE_WRAP = r"[^\S\r\n]*(?:\r\n|[\r\n])[^\S\r\n]*"
_CJK = r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\U00020000-\U000323af]"
_CJK_WRAP = re.compile(rf"(?<={_CJK}){_LINE_WRAP}(?={_CJK})")
_WORD_WRAP = re.compile(rf"(?<=[^\W\d_])[-\u2010\u00ad]{_LINE_WRAP}(?=[^\W\d_])")


def extract(path: Path) -> list[str]:
    """返回每页的文本。UTF-8 文本文件整体算一页，未知格式返回空列表。"""
    suffix = path.suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        try:
            return [path.read_text(encoding="utf-8-sig")]
        except UnicodeError:
            raise ValueError(
                tr("The document must use UTF-8 encoding.", "文档需要使用 UTF-8 编码。")
            ) from None
        except OSError:
            raise ValueError(
                tr(
                    "Check that the document exists and is readable.",
                    "无法读取文档，请检查文件是否存在且可读。",
                )
            ) from None
    if suffix == ".pdf":
        return _extract_pdf(path.absolute())
    return []


def _extract_pdf(path: Path) -> list[str]:
    backends = []
    if pdftotext := shutil.which("pdftotext"):
        backends.append(([pdftotext, "-enc", "UTF-8", "-eol", "unix", str(path), "-"], _poppler_pages))
    if sys.platform == "darwin" and (swift := shutil.which("swift")):
        script = Path(__file__).with_name("pages.swift")
        backends.append(([swift, str(script), str(path)], _pdfkit_pages))
    if not backends:
        raise ValueError(
            tr(
                "Reading PDFs requires pdftotext or the macOS Swift toolchain.",
                "读取 PDF 需要可用的 pdftotext 或 macOS Swift 工具链。",
            )
        )

    for command, decode_pages in backends:
        try:
            result = subprocess.run(command, capture_output=True, check=True, timeout=60)
            return decode_pages(result.stdout.decode("utf-8"))
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
    raise ValueError(
        tr(
            "Could not read the PDF. Check that the file exists, is complete and opens normally.",
            "无法读取 PDF，请检查文件是否存在、完整且可直接打开。",
        )
    )


def _poppler_pages(output: str) -> list[str]:
    if not output:
        raise ValueError(tr("The PDF reader returned no pages.", "PDF 未返回页面。"))
    # pdftotext 在每页后输出换页符，包括最后一页和空白页。
    return output.removesuffix("\f").split("\f")


def _pdfkit_pages(output: str) -> list[str]:
    pages = json.loads(output)
    if not isinstance(pages, list) or not pages or any(not isinstance(page, str) for page in pages):
        raise ValueError(tr("The PDF reader returned invalid page data.", "PDF 未返回有效页面。"))
    return pages


def _searchable(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _WORD_WRAP.sub("", text).replace("\u00ad", "")
    text = _CJK_WRAP.sub("", text)
    return " ".join(text.split())


def matches(pages: list[str], query: str, limit: int = 10) -> list[dict]:
    """按页码和出现顺序返回至多 limit 个包含 page 和 snippet 的结果。"""
    needle = _searchable(query).casefold()
    if not needle or limit <= 0:
        return []

    pattern = re.compile(re.escape(needle))
    results = []
    for number, page in enumerate(pages, start=1):
        display = _searchable(page)
        folded = display.casefold()
        # 德语 ß 等字符转为多个字母时，需恢复命中在原片段中的位置。
        positions = None
        seen = set()
        for hit in pattern.finditer(folded):
            start, end = hit.span()
            if len(folded) != len(display):
                if positions is None:
                    positions = [index for index, char in enumerate(display) for _ in char.casefold()]
                start, end = positions[start], positions[end - 1] + 1
            left = max(0, start - 45)
            right = min(len(display), end + 60, left + 140)
            snippet = display[left:right].strip()
            if left:
                snippet = "…" + snippet
            if right < len(display):
                snippet += "…"
            if snippet in seen:
                continue
            seen.add(snippet)
            results.append({"page": number, "snippet": snippet})
            if len(results) == limit:
                return results
    return results
