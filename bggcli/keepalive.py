"""只在用户启用且 Chrome 已连接时，安排下一次后台会话检查。"""

import os
import re
import stat
import time

from .i18n import tr

INTERVAL = 2 * 60 * 60
START_DELAY = 5
STATES = {"off", "scheduled", "active", "paused", "deferred"}
SESSION_ERRORS = {"SIGN_IN", "VERIFY", "LINK_VERIFY", "TRANSFER_VERIFY", "DOWNLOAD_LIMIT", "NO_ACCESS"}


def background_version(status):
    version = status.get("extension_version") or ""
    if status.get("mode") != "background" or not re.fullmatch(
        r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}", version
    ):
        return ()
    return tuple(map(int, version.split(".")))


def needs_recheck(status):
    # 新版扩展在返回 guest 前已完成站内恢复，旧版需要由本机程序复查。
    return status.get("session") == "guest" and (1, 4, 0) <= background_version(status) < (1, 8, 0)


def enabled(root):
    try:
        info = (root / ".keepalive").lstat()
    except FileNotFoundError:
        return False
    if not (
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.geteuid()
        and info.st_nlink == 1
        and info.st_size == 0
        and stat.S_IMODE(info.st_mode) == 0o600
    ):
        raise ValueError(tr("The keepalive setting path is in use.", "后台续期设置路径已被占用。"))
    return True


def configure(root, value):
    current = enabled(root)
    path = root / ".keepalive"
    if value == "on" and not current:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    elif value == "off" and current:
        path.unlink()
    return enabled(root)


class Schedule:
    """与本机桥接同生命周期。用户设置持久化，检查结果仅保留在内存。"""

    def __init__(self, root):
        self.root = root
        self.state = "off"
        self.due = None

    def sync(self):
        try:
            on = enabled(self.root)
            disconnected = (self.root / ".disconnected").exists()
        except (ValueError, OSError):
            on, disconnected = False, True
        if not on:
            self.state, self.due = "off", None
        elif disconnected:
            self.state, self.due = "paused", None
        elif self.state == "off":
            self.state, self.due = "scheduled", time.monotonic() + START_DELAY
        return self.state

    def delay(self):
        self.sync()
        return None if self.due is None else max(0, self.due - time.monotonic())

    def observe(self, reply):
        if self.sync() == "off" or (self.root / ".disconnected").exists():
            return
        if reply.get("session") == "signed_in" and background_version(reply) >= (1, 4, 0):
            self.state = "active"
        elif reply.get("error") in ("NETWORK", "ACCOUNT_NETWORK"):
            # 断网不等于过期。保留正常间隔，不快速重试，也不解除已有的暂停。
            if self.state == "paused":
                return
            self.state = "deferred"
        else:
            # 游客、验证、限流、拒绝等都等到下次主动操作确认登录后再恢复。
            self.state, self.due = "paused", None
            return
        self.due = time.monotonic() + INTERVAL
