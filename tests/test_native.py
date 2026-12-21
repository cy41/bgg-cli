import base64
import json
import os
import queue
import socket
import stat
import struct
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from bggcli import native

_STATUS = {"action": "status"}
_GET = {"action": "get", "file_id": 815541, "index": 2, "game": None, "filename": "示例.pdf"}


def packet(raw):
    return struct.pack("<I", len(raw)) + raw


def chunk(data, offset):
    return {"chunk": base64.b64encode(data).decode("ascii"), "offset": offset}


class NativeTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory(prefix="bgg-ipc-", dir="/tmp")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.bridge = self.root / "private" / "bridge.sock"
        location = patch.object(native, "_path", return_value=self.bridge)
        location.start()
        self.addCleanup(location.stop)

    def start_host(self, timeout=5):
        code = (
            "from pathlib import Path\n"
            "import sys\n"
            "from bggcli import native\n"
            "native._path = lambda: Path(sys.argv[1])\n"
            "native._TIMEOUT = float(sys.argv[2])\n"
            "sys.exit(native.serve())\n"
        )
        host = subprocess.Popen(
            [sys.executable, "-B", "-c", code, str(self.bridge), str(timeout)],
            cwd=Path(native.__file__).resolve().parents[1],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self.stop_host, host)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and host.poll() is None:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                try:
                    probe.connect(str(self.bridge))
                except (FileNotFoundError, ConnectionRefusedError):
                    time.sleep(0.01)
                else:
                    return host
        self.fail("模拟 Chrome host 未监听")

    def stop_host(self, host):
        host.stdin.close()
        try:
            host.wait(timeout=3)
        except subprocess.TimeoutExpired:
            host.kill()
            host.wait()
        host.stdout.close()
        host.stderr.close()

    def begin(self, host, payload, target=None):
        results = queue.Queue()

        def use_client():
            try:
                results.put(native.request(payload, target))
            except (OSError, ValueError) as error:
                results.put(error)

        Thread(target=use_client, daemon=True).start()
        outgoing = native._receive(host.stdout.fileno(), time.monotonic() + 3)
        self.assertEqual(outgoing, payload)
        return results

    def send(self, host, *messages):
        for message in messages:
            host.stdin.write(packet(json.dumps(message).encode("utf-8")))
        host.stdin.flush()

    def test_status_and_download_share_one_host_and_verify_offsets(self):
        host = self.start_host()
        self.assertEqual(stat.S_IMODE(self.bridge.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.bridge.stat().st_mode), 0o600)
        result = self.begin(host, _STATUS)
        status = {"session": "signed_in", "mode": "background", "extension_version": "1.3.0"}
        self.send(host, status)
        self.assertEqual(result.get(timeout=3), status)

        target = self.root / "attachment.pdf"
        result = self.begin(host, _GET, target)
        block = b"example" * 60_000
        self.send(
            host, chunk(block, 0), chunk(block, len(block)), {"done": True, "bytes": 2 * len(block)}
        )
        self.assertEqual(result.get(timeout=3), {"done": True, "bytes": 2 * len(block)})
        self.assertEqual(target.read_bytes(), block * 2)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

        host.stdin.close()
        self.assertEqual(host.wait(timeout=3), 0)
        self.assertFalse(self.bridge.exists())

    def test_status_diagnostics_are_restricted(self):
        message = {"session": "signed_in", "mode": "background", "extension_version": "1.3.0"}
        for session in ("signed_in", "guest", "verification_required"):
            self.assertIsNone(native._response(dict(message, session=session), "status", 0))
        for invalid in (
            dict(message, session="host_visible"),
            dict(message, session="recently_verified"),
            dict(message, session="unknown"),
            dict(message, mode="outside"),
            dict(message, extra="x"),
            dict(message, extension_version="https://outside.invalid"),
            dict(message, mode=[]),
        ):
            with self.assertRaises(ValueError):
                native._response(invalid, "status", 0)

    def test_account_limits_pause_idle_checks_but_storage_denials_do_not(self):
        host = self.start_host()
        self.assertEqual(native.maintenance("on")["state"], "scheduled")
        status = dict(mode="background", extension_version="1.4.0", session="signed_in")
        for code, state in [
            ("STORAGE_DENIED", "active"),
            ("TRANSFER_DENIED", "active"),
            ("TAB_TAKEN", "active"),
            ("DOWNLOAD_LIMIT", "paused"),
            ("LINK_VERIFY", "paused"),
        ]:
            with self.subTest(code=code):
                result = self.begin(host, _STATUS)
                self.send(host, status)
                self.assertEqual(result.get(timeout=3), status)
                result = self.begin(host, _GET, self.root / "output.pdf")
                self.send(host, {"error": code})
                self.assertEqual(result.get(timeout=3), {"error": code})
                self.assertEqual(native.maintenance()["state"], state)

    def test_status_and_errors_from_older_extensions_are_still_readable(self):
        for mode, session in (
            ("dedicated", "signed_in"),
            ("single", "recently_verified"),
            ("waiting", "host_missing"),
        ):
            message = {"session": session, "mode": mode, "extension_version": "1.2.1"}
            self.assertIsNone(native._response(message, "status", 0))
        for code in ("CONFIRM_PAGE", "HOST_VISIBLE", "HOST_MISSING", "HOST_BUSY"):
            self.assertIsNone(native._response({"error": code}, "get", 0))

    def test_background_errors_accept_only_the_code(self):
        for code in (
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
        ):
            with self.subTest(code=code):
                reply = {"error": code}
                self.assertIsNone(native._response(reply, "get", 0))
                for field in ("url", "account"):
                    with self.assertRaisesRegex(ValueError, "^Chrome 桥接消息无效。$"):
                        native._response({**reply, field: "private"}, "get", 0)
        self.assertIsNone(native._response({"error": "ACCOUNT_NETWORK"}, "status", 0))

    def test_known_browser_error_discards_partial_attachment_but_keeps_host(self):
        host = self.start_host()
        target = self.root / "partial.pdf"
        for code in ("VERIFY", "TRANSFER_NETWORK"):
            with self.subTest(code=code):
                result = self.begin(host, _GET, target)
                self.send(host, chunk(b"part", 0), {"error": code})
                self.assertEqual(result.get(timeout=3), {"error": code})
                self.assertFalse(target.exists())
        result = self.begin(host, _STATUS)
        self.send(host, {"session": "verification_required"})
        self.assertEqual(result.get(timeout=3), {"session": "verification_required"})

    def test_replayed_chunk_truncated_download_and_unlisted_error_end_session(self):
        for reply in (chunk(b"part", 0), {"done": True, "bytes": 6}, {"error": "unknown detail"}):
            with self.subTest(reply=reply):
                host = self.start_host()
                target = self.root / "partial.pdf"
                result = self.begin(host, _GET, target)
                self.send(host, chunk(b"part", 0), reply)
                self.assertIsInstance(result.get(timeout=3), native.Disconnected)
                self.assertEqual(host.wait(timeout=3), 1)
                self.assertFalse(target.exists())
                self.assertFalse(self.bridge.exists())

    def test_timed_out_request_cannot_deliver_late_frames_to_a_new_client(self):
        host = self.start_host(timeout=0.5)
        target = self.root / "timed-out.pdf"
        result = self.begin(host, _GET, target)
        self.send(host, chunk(b"part", 0))
        self.assertIsInstance(result.get(timeout=3), native.Disconnected)
        self.assertEqual(host.wait(timeout=3), 1)
        self.assertFalse(target.exists())

        host = self.start_host()
        result = self.begin(host, _STATUS)
        self.send(host, {"session": "guest"})
        self.assertEqual(result.get(timeout=3), {"session": "guest"})

    def test_client_disconnect_after_forwarding_ends_host(self):
        host = self.start_host()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(self.bridge))
            client.sendall(packet(json.dumps(_STATUS).encode("utf-8")))
            self.assertEqual(native._receive(host.stdout.fileno(), time.monotonic() + 3), _STATUS)
        self.assertEqual(host.wait(timeout=3), 1)
        self.assertFalse(self.bridge.exists())

    def test_existing_live_socket_is_not_replaced_and_stale_socket_is_reclaimed(self):
        self.bridge.parent.mkdir(mode=0o700)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as live:
            live.bind(str(self.bridge))
            self.bridge.chmod(0o600)
            live.listen(1)
            before = self.bridge.stat()
            with self.assertRaisesRegex(ValueError, "已在运行"):
                with native._listener(self.bridge):
                    self.fail("启动了第二个监听器")
            self.assertTrue(os.path.samestat(before, self.bridge.stat()))
        with native._listener(self.bridge):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                probe.connect(str(self.bridge))
        self.assertFalse(self.bridge.exists())

    def test_existing_symlink_is_never_replaced(self):
        self.bridge.parent.mkdir(mode=0o700)
        existing = self.root / "untouched"
        existing.write_text("unchanged", encoding="utf-8")
        self.bridge.symlink_to(existing)
        with self.assertRaises(ValueError):
            with native._listener(self.bridge):
                self.fail("跟随了符号链接")
        self.assertTrue(self.bridge.is_symlink())
        self.assertEqual(existing.read_text("utf-8"), "unchanged")

    def test_disconnected_does_not_create_a_file(self):
        target = self.root / "untouched.pdf"
        with self.assertRaises(native.Disconnected):
            native.request(_GET, target)
        self.assertFalse(target.exists())

    def test_ready_host_does_not_overwrite_an_existing_target(self):
        host = self.start_host()
        target = self.root / "untouched.pdf"
        target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            native.request(_GET, target)
        self.assertEqual(target.read_bytes(), b"keep")
        result = self.begin(host, _STATUS)
        self.send(host, {"session": "guest"})
        self.assertEqual(result.get(timeout=3), {"session": "guest"})

    def test_invalid_requests_are_rejected_before_connecting(self):
        requests = [
            {"action": "status", "url": "https://example.invalid"},
            {"action": "read"},
            dict(_GET, file_id=True),
            dict(_GET, filename="../fixture.pdf"),
            dict(_GET, filename="https://example.invalid/fixture.pdf"),
            dict(_GET, filename="example\0.pdf"),
        ]
        with patch.object(native, "_connection") as connect:
            for request in requests:
                with self.subTest(request=request), self.assertRaises(ValueError):
                    target = self.root / "fixture.pdf" if request["action"] == "get" else None
                    native.request(request, target)
        connect.assert_not_called()

    def test_rejects_oversized_or_ambiguous_frames(self):
        for raw in (struct.pack("<I", 1024 * 1024 + 1), packet(b'{"action":"status","action":"get"}')):
            with self.subTest(raw=raw):
                sender, receiver = socket.socketpair()
                with sender, receiver:
                    sender.sendall(raw)
                    with self.assertRaises(ValueError):
                        native._receive(receiver.fileno(), time.monotonic() + 1)

    def test_checks_cumulative_byte_limit_and_terminal_size(self):
        with patch.object(native, "_MAX_FILE", 4):
            self.assertEqual(native._response(chunk(b"xy", 2), "get", 2), b"xy")
            self.assertIsNone(native._response({"done": True, "bytes": 4}, "get", 4))
            for message in (chunk(b"xyz", 2), {"done": True, "bytes": 3}, {"done": True, "bytes": True}):
                with self.subTest(message=message), self.assertRaises(ValueError):
                    native._response(message, "get", 2)
