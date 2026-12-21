"""CLI 界面语言与当前资料库的语言偏好。"""

from __future__ import annotations

import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import NamedTemporaryFile

# 单独调用库时保留原来的诊断语言。CLI 每次执行都按偏好重新选择，默认英文。
_current = ContextVar("bgg_locale", default="zh")


def tr(en: str, zh: str) -> str:
    return zh if _current.get() == "zh" else en


@contextmanager
def using(locale: str):
    token = _current.set(locale)
    try:
        yield
    finally:
        _current.reset(token)


def normalize(value: str) -> str:
    code = value.strip().lower().replace("_", "-")
    if code in ("zh", "zh-cn", "zh-hans"):
        return "zh"
    if code in ("en", "en-us", "en-gb"):
        return "en"
    raise ValueError(tr("Choose en or zh for the CLI language.", "界面语言请选择 en 或 zh。"))


def saved_locale(root: Path) -> str | None:
    path = root / ".locale"
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        with path.open("rb") as f:
            return normalize(f.read(32).decode("ascii"))
    except (OSError, ValueError):
        # 旧配置或损坏的偏好文件不能阻止查询和重置。
        return None


def set_locale(root: Path, value: str) -> None:
    path = root / ".locale"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(tr("The language preference path is in use.", "语言偏好路径已被占用。"))
    if value == "reset":
        path.unlink(missing_ok=True)
        return
    locale = normalize(value)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # 同一资料库可能同时运行多个命令。只让读者看见完整偏好。
    with NamedTemporaryFile(dir=root, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write((locale + "\n").encode("ascii"))
            f.flush()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def preference(root: Path, flag: str | None) -> dict:
    saved = saved_locale(root)
    if flag is not None:
        locale, source = normalize(flag), "flag"
    elif os.environ.get("BGG_LOCALE"):
        try:
            locale = normalize(os.environ["BGG_LOCALE"])
        except ValueError as exc:
            raise ValueError(f"BGG_LOCALE · {exc}") from None
        source = "environment"
    elif saved:
        locale, source = saved, "saved"
    else:
        locale, source = "en", "default"
    return {"locale": locale, "source": source, "saved": saved}
