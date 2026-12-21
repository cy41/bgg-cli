"""使用本机 macOS Vision 补全没有文本的页面。"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .i18n import tr

_SOURCE = Path(__file__).resolve().with_name("ocr.swift")
_BINARY = _SOURCE.parents[1] / "output" / "bin" / "ocr"
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
_TIMEOUT = 180


def recognize(path: Path, pages: list[str]) -> list[str]:
    """补全 PDF 的空白页，或者在图片首次识别时返回单页文本。"""
    output = list(pages)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        indices = [index for index, text in enumerate(pages) if not text.strip()]
    elif suffix in _IMAGE_SUFFIXES and not pages:
        indices = [0]
        output.append("")
    else:
        return output
    if not indices:
        return output

    if sys.platform != "darwin":
        raise ValueError(tr("Local OCR requires macOS Vision.", "本地 OCR 需要 macOS Vision。"))
    if _BINARY.is_file() and os.access(_BINARY, os.X_OK):
        command = [str(_BINARY)]
    elif (swift := shutil.which("swift")) and _SOURCE.is_file():
        command = [swift, str(_SOURCE)]
    else:
        raise ValueError(
            tr(
                "Local OCR tool not found. Check the macOS Swift toolchain.",
                "找不到本地 OCR 工具，请检查 macOS Swift 工具链。",
            )
        )

    try:
        result = subprocess.run(
            command + [str(path.absolute())],
            input=json.dumps(indices).encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=_TIMEOUT,
        )
        recognized = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError(tr("Local OCR timed out.", "本地 OCR 超时。")) from None
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError(
            tr(
                "OCR failed. Check that the file opens and macOS Vision is available.",
                "本地 OCR 无法识别此文件，请检查文件和 macOS Vision 是否可用。",
            )
        ) from None

    if (
        not isinstance(recognized, list)
        or len(recognized) != len(indices)
        or any(not isinstance(text, str) for text in recognized)
    ):
        raise ValueError(
            tr(
                "Local OCR returned an invalid page count or invalid text.",
                "本地 OCR 返回的页数或文本无效。",
            )
        )
    for index, text in zip(indices, recognized):
        output[index] = text
    return output
