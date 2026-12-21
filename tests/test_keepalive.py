"""使用临时的本机桥接目录、可控时钟和模拟 Chrome 检查空闲任务。"""

import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import keepalive, native


class KeepaliveTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="bgg-idle-", dir="/tmp")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "private"
        path = patch.object(native, "_path", return_value=self.root / "bridge.sock")
        self.addCleanup(path.stop)
        path.start()
        clock = patch.object(keepalive, "time")
        self.addCleanup(clock.stop)
        self.clock = clock.start()
        self.clock.monotonic.return_value = 0
        self.schedule = keepalive.Schedule(self.root)

    def test_default_off_and_no_chrome_no_install_or_connection_attempts(self):
        self.assertEqual(native.maintenance(), {"enabled": False, "state": "off"})
        self.assertFalse(self.root.exists())
        self.assertIsNone(self.schedule.delay())
        self.assertEqual(native.maintenance("on"), {"enabled": True, "state": "waiting"})
        marker = self.root / ".keepalive"
        self.assertEqual(stat.S_IMODE(marker.stat().st_mode), 0o600)
        self.assertEqual(marker.read_bytes(), b"")
        self.assertEqual(set(self.root.iterdir()), {marker})
        self.assertEqual(native.maintenance()["state"], "waiting")
        self.assertEqual(native.maintenance("off")["state"], "off")
        self.assertFalse(marker.exists())
        self.assertIsNone(self.schedule.delay())

    def test_no_touching_foreign_files_or_symlinks(self):
        self.root.mkdir(mode=0o700)
        path = self.root / ".keepalive"
        other = self.root / "existing"
        other.write_text("original")
        path.symlink_to(other)
        for value in ("on", "off", None):
            with self.assertRaises(ValueError):
                native.maintenance(value)
            self.assertIsNone(self.schedule.delay())
        self.assertEqual(other.read_text(), "original")
        self.assertTrue(path.is_symlink())
        path.unlink()
        path.write_text("foreign")
        with self.assertRaises(ValueError):
            native.maintenance("off")
        self.assertEqual(path.read_text(), "foreign")

    def test_fresh_connection_idle_deadline_and_late_logout(self):
        native.maintenance("on")
        self.assertEqual(self.schedule.delay(), keepalive.START_DELAY)
        self.clock.monotonic.return_value = 2
        self.schedule.observe(dict(session="signed_in", mode="background", extension_version="1.4.0"))
        self.assertEqual(self.schedule.delay(), 7200)
        self.clock.monotonic.return_value = 7201
        self.assertEqual(self.schedule.delay(), 1)
        with patch.object(native, "_send") as send:
            native._idle_check(0, 1, self.schedule)
            self.clock.monotonic.return_value = 7202
            self.assertEqual(self.schedule.delay(), 0)
            (self.root / ".disconnected").touch()
            native._idle_check(0, 1, self.schedule)
            send.assert_not_called()
        self.assertIsNone(self.schedule.delay())
        self.assertEqual(self.schedule.state, "paused")
        (self.root / ".disconnected").unlink()
        self.assertIsNone(self.schedule.delay())
        self.schedule.observe(dict(session="signed_in", mode="background", extension_version="1.4.0"))
        self.assertEqual(self.schedule.delay(), 7200)
        native.maintenance("off")
        self.assertIsNone(self.schedule.delay())

    def test_denial_verification_and_guest_pause_until_a_fresh_confirmation(self):
        native.maintenance("on")
        for reply in (
            {"session": "guest"},
            {"session": "verification_required"},
            {"mode": "dedicated", "session": "signed_in"},
            {"error": "NO_ACCESS"},
            {"error": "DOWNLOAD_LIMIT"},
        ):
            with self.subTest(reply=reply):
                self.schedule.observe(reply)
                self.assertEqual(self.schedule.state, "paused")
                self.assertIsNone(self.schedule.delay())
                self.schedule.observe({"error": "ACCOUNT_NETWORK"})
                self.assertIsNone(self.schedule.delay())
                self.schedule.observe(
                    dict(session="signed_in", mode="background", extension_version="1.4.0")
                )
                self.assertEqual(self.schedule.delay(), 7200)
                self.schedule.observe({"error": "ACCOUNT_NETWORK"})
                self.assertEqual(self.schedule.state, "deferred")
                self.assertEqual(self.schedule.delay(), 7200)

    def test_idle_recheck_only_for_older_guest_respects_disabling_during_check(self):
        signed_in = dict(session="signed_in", mode="background", extension_version="1.4.0")
        guest = dict(signed_in, session="guest")
        for replies, state in (
            ([guest, signed_in], "active"),
            ([guest, guest], "paused"),
            ([dict(guest, extension_version="1.8.0")], "paused"),
            ([{"error": "DOWNLOAD_LIMIT"}], "paused"),
            ([{"error": "ACCOUNT_NETWORK"}], "deferred"),
        ):
            with self.subTest(replies=replies):
                native.maintenance("on")
                schedule = keepalive.Schedule(self.root)
                self.clock.monotonic.return_value = 0
                schedule.sync()
                self.clock.monotonic.return_value = 6
                with (
                    patch.object(native, "_send") as send,
                    patch.object(native, "_receive", side_effect=replies),
                ):
                    native._idle_check(0, 1, schedule)
                self.assertEqual(
                    [m.args[1] for m in send.call_args_list], [{"action": "status"}] * len(replies)
                )
                self.assertEqual(schedule.state, state)

        def disable(*args, **kwargs):
            keepalive.configure(self.root, "off")
            return guest

        self.schedule.sync()
        self.clock.monotonic.return_value = 15
        with (
            patch.object(native, "_send") as send,
            patch.object(native, "_receive", side_effect=disable),
        ):
            native._idle_check(0, 1, self.schedule)
        send.assert_called_once()
        self.assertEqual(self.schedule.state, "off")
