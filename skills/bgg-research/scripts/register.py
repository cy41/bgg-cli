"""只注册当前用户的本机通信程序，扩展由用户在目标 Chrome 个人资料中启用。"""

import base64
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

NAME = "com.bggcli.bridge"
ROOT = Path(__file__).resolve().parents[1]
# CLI 通过 runpy 注入语言选择函数。独立安装脚本不依赖 bggcli。
tr = globals().get("tr", lambda en, zh: zh)
_HOST_DIR = ("Library", "Application Support", "Google", "Chrome", "NativeMessagingHosts")


def _directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(
            tr(
                "You must own the native messaging host directory. Other users must not have write access.",
                "本机通信程序目录必须由当前用户拥有且不能由其他用户写入。",
            )
        )


def _manifest_folder():
    folder = Path.home().resolve()
    _directory(folder)
    for part in _HOST_DIR:
        folder /= part
        folder.mkdir(exist_ok=True, mode=0o700)
        _directory(folder)
    return folder


def _host(*, restore_executable=False):
    host = ROOT / "scripts/bgg-native"
    _directory(ROOT)
    _directory(host.parent)
    try:
        info = host.lstat()
    except FileNotFoundError:
        raise ValueError(
            tr("The bgg-native executable is missing.", "缺少可执行的 bgg-native。")
        ) from None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(
            tr(
                "You must own the bgg-native executable. Other users must not have write access.",
                "bgg-native 必须是当前用户拥有的可执行文件，且不能由其他用户写入。",
            )
        )
    if not info.st_mode & stat.S_IXUSR:
        # npm 或解压工具可能丢失执行位。只修复已核验的、独占的本机程序。
        if not restore_executable or info.st_nlink != 1:
            raise ValueError(tr("bgg-native must be executable.", "bgg-native 必须是可执行文件。"))
        fd = os.open(host, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            now = os.fstat(fd)
            if (
                not os.path.samestat(info, now)
                or now.st_mode != info.st_mode
                or now.st_uid != info.st_uid
                or now.st_nlink != 1
            ):
                raise ValueError(
                    tr(
                        "The native messaging host has changed. Reinstall it.",
                        "本机通信程序已变更，请重新安装。",
                    )
                )
            os.fchmod(fd, stat.S_IMODE(info.st_mode) | stat.S_IXUSR)
        finally:
            os.close(fd)
    return host


def _extension_dir():
    return ROOT / ("assets/chrome" if (ROOT / "SKILL.md").is_file() else "chrome")


def _extension_id():
    try:
        extension = json.loads((_extension_dir() / "manifest.json").read_text("utf-8"))
        key = base64.b64decode(extension["key"], validate=True)
        if not key:
            raise ValueError
    except (KeyError, OSError, TypeError, ValueError):
        raise ValueError(
            tr(
                "The Chrome extension has no valid public key for registration.",
                "Chrome 扩展缺少有效的公开注册密钥。",
            )
        ) from None
    fingerprint = hashlib.sha256(key).hexdigest()
    return fingerprint[:32].translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))


def _check_existing(path, expected):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_size > 8192
            ):
                raise ValueError
            if json.load(stream) != expected:
                raise ValueError
    except (OSError, ValueError):
        raise ValueError(
            tr(
                "The native messaging host path is already in use. The existing registration is unchanged.",
                "本机通信程序路径已被占用，未覆盖。",
            )
        ) from None


def register(*, restore_executable=False):
    host = _host(restore_executable=restore_executable)
    identifier = _extension_id()
    info = dict(
        name=NAME,
        description="BGG CLI",
        path=str(host),
        type="stdio",
        allowed_origins=[f"chrome-extension://{identifier}/"],
    )
    folder = _manifest_folder()
    path = folder / (NAME + ".json")
    with tempfile.TemporaryDirectory(prefix=".bgg-native-", dir=folder) as work:
        staged = Path(work) / path.name
        with staged.open("w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(info, stream, ensure_ascii=False, indent=2)
        try:
            # 同目录硬链接原子占位，另一个安装过程先写入时不会覆盖它。
            os.link(staged, path)
        except FileExistsError:
            _check_existing(path, info)
    return path


if __name__ == "__main__":
    try:
        register()
        print("Chrome 扩展目录", _extension_dir())
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
