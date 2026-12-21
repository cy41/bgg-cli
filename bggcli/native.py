"""Chrome Native Messaging 与本机命令行之间的私有桥接。"""

import base64
import errno
import fcntl
import json
import os
import re
import select
import socket
import stat
import struct
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import keepalive
from .i18n import tr

_FRAME = struct.Struct("<I")
_MAX_FRAME = 1024 * 1024
_MAX_FILE = 128 * 1024 * 1024
_TIMEOUT = 120
_CONNECT_TIMEOUT = 1
LEGACY_ERRORS = {"CONFIRM_PAGE", "HOST_VISIBLE", "HOST_MISSING", "HOST_BUSY"}
_ERRORS = LEGACY_ERRORS | {
    "ERROR",
    "NO_FILE",
    "MISMATCH",
    "NETWORK",
    "ACCOUNT_NETWORK",
    "CATALOG_NETWORK",
    "LINK_NETWORK",
    "TRANSFER_NETWORK",
    "NO_WINDOW",
    "TAB_TAKEN",
    "TAB_CLOSED",
    "TAB_TIMEOUT",
    "TAB_CLEANUP",
    "CATALOG_DENIED",
    "LINK_VERIFY",
    "LINK_DENIED",
    "TRANSFER_VERIFY",
    "TRANSFER_DENIED",
    "STORAGE_DENIED",
    "DOWNLOAD_LIMIT",
    "NO_ACCESS",
    "VERIFY",
    "SIGN_IN",
    "UNSUPPORTED",
}
_BACKGROUND_SESSIONS = {"signed_in", "guest", "verification_required"}
_LEGACY_SESSIONS = _BACKGROUND_SESSIONS | {
    "recently_verified",
    "host_missing",
    "host_visible",
    "host_busy",
}
_DISCONNECTED = (
    "The BGG Chrome extension is disconnected or the bridge was interrupted.",
    "未连接 BGG Chrome 扩展，或桥接已中断。",
)
_INVALID = ("Invalid Chrome bridge message.", "Chrome 桥接消息无效。")


class Disconnected(ValueError):
    """当前没有可用的 Chrome Native Messaging 会话。"""


def _path():
    return Path.home() / ".local/share/bgg-cli/bridge.sock"


def _private_directory(path, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
    ):
        raise ValueError(
            tr(
                "The BGG bridge directory must belong to the current user with permissions 0700.",
                "BGG 桥接目录必须由当前用户独占（0700）。",
            )
        )


def _socket_info(path):
    info = path.lstat()
    if (
        not stat.S_ISSOCK(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o600
    ):
        raise ValueError(
            tr(
                "The BGG bridge socket must belong to the current user with permissions 0600.",
                "BGG 桥接套接字必须由当前用户独占（0600）。",
            )
        )
    return info


def _peer_is_owner(connection):
    if sys.platform == "darwin":
        # macOS 的 LOCAL_PEERCRED 返回 xucred，首两个字段为版本和用户 ID。
        record = connection.getsockopt(0, socket.LOCAL_PEERCRED, 76)
        _, uid = struct.unpack_from("=II", record)
    elif hasattr(socket, "SO_PEERCRED"):
        record = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        _, uid, _ = struct.unpack("=iII", record)
    else:
        return False
    return uid == os.geteuid()


def _unlink_if_same(path, info):
    try:
        current = path.lstat()
    except FileNotFoundError:
        return
    if os.path.samestat(info, current):
        path.unlink()


def _remove_stale_socket(path):
    try:
        info = _socket_info(path)
    except FileNotFoundError:
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(_CONNECT_TIMEOUT)
        try:
            probe.connect(str(path))
        except OSError as exc:
            if exc.errno != errno.ECONNREFUSED:
                raise
        else:
            raise ValueError(tr("The BGG bridge is already running.", "BGG 桥接已在运行。"))
    _unlink_if_same(path, info)


@contextmanager
def _listener(path):
    _private_directory(path.parent, create=True)
    lock = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(lock)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise ValueError(
                tr(
                    "The BGG bridge lock must belong to the current user with permissions 0600.",
                    "BGG 桥接锁必须由当前用户独占（0600）。",
                )
            )
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _remove_stale_socket(path)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            bound = path.lstat()
            try:
                path.chmod(0o600)
                listener.listen(4)
                yield listener
            finally:
                _unlink_if_same(path, bound)
    finally:
        os.close(lock)


def _one_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(tr(*_INVALID))
        result[key] = value
    return result


def _wait(fd, deadline, writing=False, cancel=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Disconnected(tr(*_DISCONNECTED))
    reads = [] if writing else [fd]
    writes = [fd] if writing else []
    if cancel is not None:
        reads.append(cancel)
    ready, writable, _ = select.select(reads, writes, [], remaining)
    if cancel in ready or not (ready or writable):
        raise Disconnected(tr(*_DISCONNECTED))


def _read_exact(fd, size, deadline, cancel):
    data = bytearray()
    while len(data) < size:
        _wait(fd, deadline, cancel=cancel)
        try:
            block = os.read(fd, size - len(data))
        except BlockingIOError:
            continue
        if not block:
            raise Disconnected(tr(*_DISCONNECTED))
        data.extend(block)
    return data


def _receive(fd, deadline, cancel=None):
    (size,) = _FRAME.unpack(_read_exact(fd, _FRAME.size, deadline, cancel))
    if not 0 < size <= _MAX_FRAME:
        raise ValueError(tr(*_INVALID))
    raw = _read_exact(fd, size, deadline, cancel)
    try:
        message = json.loads(raw.decode("utf-8"), object_pairs_hook=_one_object)
    except (ValueError, RecursionError):
        raise ValueError(tr(*_INVALID)) from None
    if not isinstance(message, dict):
        raise ValueError(tr(*_INVALID))
    return message


def _send(fd, message, deadline, cancel=None):
    raw = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not 0 < len(raw) <= _MAX_FRAME:
        raise ValueError(tr(*_INVALID))
    packet = memoryview(_FRAME.pack(len(raw)) + raw)
    while packet:
        _wait(fd, deadline, writing=True, cancel=cancel)
        try:
            written = os.write(fd, packet[:65536])
        except BlockingIOError:
            continue
        if not written:
            raise Disconnected(tr(*_DISCONNECTED))
        packet = packet[written:]


def _number(value):
    return type(value) is int and 0 < value <= 9_999_999_999


def _parameters(message):
    if isinstance(message, dict) and message == {"action": "status"}:
        return message
    if not isinstance(message, dict) or set(message) != {
        "action",
        "file_id",
        "index",
        "game",
        "filename",
    }:
        raise ValueError(tr(*_INVALID))
    name = message["filename"]
    if (
        message["action"] != "get"
        or not _number(message["file_id"])
        or not _number(message["index"])
        or (message["game"] is not None and not _number(message["game"]))
        or not isinstance(name, str)
        or not name.strip()
        or name in {".", ".."}
        or any(ord(c) < 32 or 0x7F <= ord(c) <= 0x9F or c in "/\\:" for c in name)
    ):
        raise ValueError(tr(*_INVALID))
    try:
        length = len(name.encode("utf-8"))
    except UnicodeError:
        raise ValueError(tr(*_INVALID)) from None
    if length > 255:
        raise ValueError(tr(*_INVALID))
    return message


def _response(message, action, offset):
    if set(message) == {"error"} and isinstance(message["error"], str) and message["error"] in _ERRORS:
        return None
    if action == "status":
        mode = message.get("mode")
        sessions = _BACKGROUND_SESSIONS if mode == "background" else _LEGACY_SESSIONS
        if not isinstance(message.get("session"), str) or message["session"] not in sessions:
            raise ValueError(tr(*_INVALID))
        if set(message) == {"session"}:
            return None
        if (
            set(message) == {"session", "mode", "extension_version"}
            and mode in ("background", "single", "dedicated", "waiting")
            and isinstance(message["extension_version"], str)
            and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}", message["extension_version"])
        ):
            return None
    elif set(message) == {"chunk", "offset"}:
        if (
            type(message["offset"]) is not int
            or message["offset"] != offset
            or not isinstance(message["chunk"], str)
        ):
            raise ValueError(tr(*_INVALID))
        try:
            block = base64.b64decode(message["chunk"], validate=True)
        except ValueError:
            raise ValueError(tr(*_INVALID)) from None
        if not block or offset + len(block) > _MAX_FILE:
            raise ValueError(tr(*_INVALID))
        return block
    elif (
        set(message) == {"done", "bytes"}
        and message["done"] is True
        and type(message["bytes"]) is int
        and 0 < offset == message["bytes"] <= _MAX_FILE
    ):
        return None
    raise ValueError(tr(*_INVALID))


def _relay(client, chrome_in, chrome_out, schedule):
    deadline = time.monotonic() + _TIMEOUT
    try:
        if not _peer_is_owner(client):
            return True
        initial_deadline = min(deadline, time.monotonic() + _CONNECT_TIMEOUT)
        message = _receive(client.fileno(), initial_deadline, cancel=chrome_in)
        # 这是本机控制消息，永远不转发给 Chrome。
        if message == {"action": "keepalive"}:
            _send(client.fileno(), {"state": schedule.sync()}, deadline)
            return True
        payload = _parameters(message)
    except (OSError, ValueError):
        return True
    offset = 0
    try:
        _send(chrome_out, payload, deadline, cancel=client.fileno())
        while True:
            reply = _receive(chrome_in, deadline, cancel=client.fileno())
            block = _response(reply, payload["action"], offset)
            if payload["action"] == "status" or reply.get("error") in keepalive.SESSION_ERRORS:
                schedule.observe(reply)
            _send(client.fileno(), reply, deadline)
            if block is None:
                return True
            offset += len(block)
    except (OSError, ValueError):
        # Chrome 的迟到消息没有请求编号。已转发的请求中断后，结束这个会话。
        return False


def _idle_check(chrome_in, chrome_out, schedule):
    # 与正常命令共用单一串行通道，超时后结束本次连接，防止迟到的消息串到下载。
    if schedule.delay() != 0:
        return
    deadline = time.monotonic() + _TIMEOUT
    for attempt in range(2):
        _send(chrome_out, {"action": "status"}, deadline)
        reply = _receive(chrome_in, deadline, cancel=None)
        _response(reply, "status", 0)
        if attempt or not keepalive.needs_recheck(reply) or schedule.delay() != 0:
            schedule.observe(reply)
            return


def serve():
    """从标准输入输出读写 Chrome 协议，只监听当前用户的 Unix 套接字。"""
    chrome_in, chrome_out = sys.stdin.fileno(), sys.stdout.fileno()
    try:
        os.set_blocking(chrome_in, False)
        os.set_blocking(chrome_out, False)
        with _listener(_path()) as listener:
            schedule = keepalive.Schedule(_path().parent)
            while True:
                ready, _, _ = select.select([chrome_in, listener], [], [], schedule.delay())
                if chrome_in in ready:
                    return 0
                if not ready:
                    _idle_check(chrome_in, chrome_out, schedule)
                    continue
                client, _ = listener.accept()
                with client:
                    client.setblocking(False)
                    if not _relay(client, chrome_in, chrome_out, schedule):
                        return 1
    except (OSError, ValueError):
        return 1


@contextmanager
def _connection():
    path = _path()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        try:
            _private_directory(path.parent)
            _socket_info(path)
            connection.settimeout(_CONNECT_TIMEOUT)
            connection.connect(str(path))
            if not _peer_is_owner(connection):
                raise Disconnected(tr(*_DISCONNECTED))
            connection.setblocking(False)
        except OSError:
            raise Disconnected(tr(*_DISCONNECTED)) from None
        yield connection.fileno()


def maintenance(value=None):
    """读取或切换共享连接的后台检查。旧版桥接不处理控制消息，等待下次连接。"""
    root = _path().parent
    if value == "on" or root.exists():
        _private_directory(root, create=value == "on")
    on = keepalive.configure(root, value)
    if not on and value != "off":
        return {"enabled": False, "state": "off"}
    try:
        with _connection() as fd:
            # 切换已保存在本机，不因另一条连接正在下载而长时间阻塞。
            deadline = time.monotonic() + _CONNECT_TIMEOUT
            _send(fd, {"action": "keepalive"}, deadline)
            reply = _receive(fd, deadline, cancel=None)
    except (Disconnected, ConnectionError):
        return {"enabled": on, "state": "waiting" if on else "off"}
    if (
        set(reply) != {"state"}
        or not isinstance(reply["state"], str)
        or reply["state"] not in keepalive.STATES
    ):
        raise ValueError(tr(*_INVALID))
    return {"enabled": on, "state": reply["state"]}


def _exchange(fd, payload, output=None):
    deadline = time.monotonic() + _TIMEOUT
    offset = 0
    try:
        _send(fd, payload, deadline)
        while True:
            message = _receive(fd, deadline)
            block = _response(message, payload["action"], offset)
            if block is None:
                return message
            output.write(block)
            offset += len(block)
    except ConnectionError:
        raise Disconnected(tr(*_DISCONNECTED)) from None


def request(payload, target=None):
    """发起单个请求。下载到调用者临时目录中尚不存在的文件。"""
    payload = _parameters(payload)
    download = payload["action"] == "get"
    if download != (target is not None):
        raise ValueError(
            tr("Only attachment requests require a temporary file.", "只有附件请求需要临时文件。")
        )
    with _connection() as fd:
        if not download:
            return _exchange(fd, payload)
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        original = os.fstat(handle)
        complete = False
        try:
            with os.fdopen(handle, "wb") as output:
                result = _exchange(fd, payload, output)
            complete = result.get("done") is True
            return result
        finally:
            if not complete:
                _unlink_if_same(Path(target), original)
