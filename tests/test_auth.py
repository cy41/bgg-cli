"""在隔离资料库复核附件按需认证、等待与失败边界。"""

import contextlib
import io
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bggcli import auth, cli, native, public, setup, web

_READY = {"session": "signed_in", "mode": "background", "extension_version": "1.4.0"}
_GUEST = {**_READY, "session": "guest"}


class AuthTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.start(
            patch.dict(os.environ, HOME=work.name, BGG_HOME=work.name, BGG_LOCALE="", BGG_TOKEN="")
        )
        self.install = self.start(patch.object(setup, "install"))
        self.request = self.start(
            patch.object(native, "request", side_effect=AssertionError("意外调用"))
        )
        self.read = self.start(patch.object(public.Reader, "read", autospec=True))
        self.read.return_value = dict(
            url=web.SITE + "/filepage/23",
            title="Example",
            game_id=5,
            language="English",
            attachments=[dict(name="rules.txt", date="2026", index=1)],
        )
        self.clock = self.start(patch.object(auth, "time"))
        self.now = 0
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.sleep

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def sleep(self, seconds):
        self.assertGreater(seconds, 0)
        self.now += seconds
        self.assertLessEqual(self.now, 180)

    def run_cli(self, *args, code=0, terminal=False):
        out, err = io.StringIO(), io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            patch.object(sys.stdin, "isatty", return_value=terminal),
            patch.object(err, "isatty", return_value=terminal),
        ):
            result = cli.main([*args] if terminal else [*args, "--json"])
        self.assertEqual(result, code, (out.getvalue(), err.getvalue()))
        if terminal:
            return out.getvalue(), err.getvalue()
        self.assertFalse((out if code == 1 else err).getvalue())
        return json.loads((err if code == 1 else out).getvalue())

    def test_live_download_resumes_after_setup_and_sign_in_then_cache_skips_everything(self):
        states = [native.Disconnected(), native.Disconnected(), _GUEST, _GUEST, _READY]

        def transfer(message, path):
            if message["action"] == "status":
                state = states.pop(0)
                if isinstance(state, Exception):
                    raise state
                return state
            self.assertEqual(states, [])
            self.assertEqual(message["action"], "get")
            path.write_bytes(b"rules")
            return {"done": True, "bytes": 5}

        self.request.side_effect = transfer
        out, err = self.run_cli("get", "23", "--game", "5", terminal=True)
        self.assertIn("Chrome", out)
        self.assertEqual(err.count("https://boardgamegeek.com/login"), 1)
        self.assertNotIn("chrome://extensions", err)
        self.assertEqual(self.request.call_count, 6)
        self.install.assert_called_once_with("chrome")
        self.run_cli("logout")
        self.assertTrue(self.run_cli("get", "23", "--game", "5")["cached"])
        error = self.run_cli("get", "23", "--refresh", code=1)
        self.assertEqual(error["next_action"], "reconnect")
        self.read.assert_called_once()
        self.assertEqual(self.request.call_count, 6)
        self.install.assert_called_once()

    def test_json_confirms_guest_after_background_reconnect_by_default(self):
        self.request.side_effect = [native.Disconnected(), _GUEST, _GUEST]
        result = self.run_cli("login", code=6)
        self.assertEqual(result["next_action"], "sign_in")
        self.assertIn("/login", result["hint"])
        self.install.assert_called_once_with("chrome")
        self.clock.sleep.assert_called_once()
        self.assertEqual(self.request.call_count, 3)

    def test_silent_recovery_does_not_prompt_in_a_terminal_or_json(self):
        for terminal in (True, False):
            with self.subTest(terminal=terminal):
                states = [_GUEST, _READY]

                def transfer(message, path):
                    if message["action"] == "status":
                        return states.pop(0)
                    self.assertFalse(states)
                    path.write_bytes(b"rules")
                    return {"done": True, "bytes": 5}

                self.request.side_effect = transfer
                result = self.run_cli("get", "23", "--refresh", terminal=terminal)
                if terminal:
                    self.assertEqual(result[1], "")
                else:
                    self.assertFalse(result["cached"])
                self.assertEqual(self.request.call_count, 3)
                self.request.reset_mock()
        self.clock.sleep.assert_not_called()
        self.install.assert_not_called()

    def test_guest_recheck_distinguishes_verification_denial_and_network(self):
        self.request.side_effect = [_GUEST, {**_READY, "session": "verification_required"}]
        self.assertEqual(self.run_cli("status", code=6)["next_action"], "verify")
        self.request.side_effect = [_GUEST, _READY]
        self.assertEqual(self.run_cli("status")["session"], "signed_in")
        for error in ("ACCOUNT_NETWORK", "NO_ACCESS", "DOWNLOAD_LIMIT"):
            self.request.side_effect = [_GUEST, {"error": error}]
            result = self.run_cli("get", "23", code=1)
            self.assertNotIn("next_action", result)
            self.assertNotIn("sign in", result["error"].lower())
        self.install.assert_not_called()

    def test_updated_extension_already_confirms_guest(self):
        self.request.side_effect = [dict(_GUEST, extension_version="1.8.0")]
        self.assertEqual(self.run_cli("login", code=6)["next_action"], "sign_in")
        self.request.assert_called_once()

    def test_terminal_wait_and_prompts_are_bounded(self):
        self.request.side_effect = native.Disconnected()
        out, err = self.run_cli("login", "--locale", "zh", terminal=True, code=6)
        self.assertEqual(self.now, 180)
        self.assertEqual(err.count("chrome://extensions"), 1)
        self.assertIn("加载已解压的扩展程序", err)
        self.assertIn(str(web.EXTENSION), out)
        self.install.assert_called_once_with("chrome")

    def test_verification_required_then_signed_in_does_not_reinstall(self):
        self.request.side_effect = [{**_READY, "session": "verification_required"}, _READY]
        result = self.run_cli("login", "--wait", "30")
        self.assertEqual(result["session"], "signed_in")
        self.assertNotIn("next_action", result)
        self.assertEqual(self.request.call_count, 2)
        self.install.assert_not_called()

    def test_one_shot_reports_only_the_pending_action(self):
        self.request.side_effect = None
        for state, action in (
            (_GUEST, "sign_in"),
            ({**_READY, "session": "verification_required"}, "verify"),
            ({**_READY, "extension_version": "1.3.0"}, "reload_extension"),
        ):
            with self.subTest(action=action):
                self.request.return_value = state
                result = self.run_cli("login", "--wait", "0", code=6)
                self.assertEqual(result["next_action"], action)
                failure = self.run_cli("get", "23", "--wait", "0", code=1)
                self.assertEqual(failure["next_action"], action)
                self.assertEqual(failure["session"], state["session"])
                self.assertEqual(failure["hint"], result["hint"])
        self.install.assert_not_called()
        self.clock.sleep.assert_not_called()

    def test_no_transfer_replay_or_automatic_registration_on_denial(self):
        for failure in ("DOWNLOAD_LIMIT", "LINK_DENIED", "NO_WINDOW", "TAB_TAKEN"):
            self.request.side_effect = [_READY, {"error": failure}]
            result = self.run_cli("get", "23", "--wait", "60", code=1)
            if failure == "NO_WINDOW":
                self.assertEqual(result["next_action"], "open_window")
            else:
                self.assertNotIn("next_action", result)
            self.assertEqual(self.request.call_count, 2)
            self.request.reset_mock()
        self.install.assert_not_called()
        self.clock.sleep.assert_not_called()

    def test_transfer_sign_in_error_is_confirmed_without_replaying_the_download(self):
        for checks, action in (
            ([_READY], None),
            ([_GUEST, _READY], None),
            ([_GUEST, _GUEST], "sign_in"),
            ([dict(_READY, session="verification_required")], "verify"),
            ([{"error": "NO_ACCESS"}], None),
        ):
            with self.subTest(action=action, checks=checks):
                self.request.side_effect = [_READY, {"error": "SIGN_IN"}, *checks]
                result = self.run_cli("get", "23", "--refresh", code=1)
                self.assertEqual(result.get("next_action"), action)
                if action is None:
                    self.assertNotIn("sign in", result["error"].lower())
                requests = [call.args[0]["action"] for call in self.request.call_args_list]
                self.assertEqual(requests, ["status", "get"] + ["status"] * len(checks))
                self.request.reset_mock()

    def test_only_page_timeout_before_a_transfer_can_retry_once(self):
        responses = [_READY, {"error": "TAB_TIMEOUT"}, {"done": True, "bytes": 5}]

        def transfer(message, path):
            reply = responses.pop(0)
            if "done" in reply:
                path.write_bytes(b"rules")
            return reply

        self.request.side_effect = transfer
        result = self.run_cli("get", "23", "--refresh")
        self.assertFalse(result["cached"])
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(self.request.call_args_list[1], self.request.call_args_list[2])
        self.request.reset_mock()
        self.request.side_effect = [_READY, {"error": "TAB_TIMEOUT"}, {"error": "TAB_TIMEOUT"}]
        failed = self.run_cli("get", "23", "--refresh", code=1)
        self.assertIn("timed out", failed["error"])
        self.assertEqual(self.request.call_count, 3)
        self.assertNotIn("next_action", failed)
        self.install.assert_not_called()

    def test_network_failure_is_not_a_login_prompt(self):
        self.request.side_effect = [{"error": "ACCOUNT_NETWORK"}]
        failed = self.run_cli("login", "--wait", "60", code=1)
        self.assertNotIn("next_action", failed)
        self.assertIn("network", failed["error"])
        self.request.assert_called_once()
        self.install.assert_not_called()

    def test_status_and_invalid_selection_have_no_side_effects(self):
        self.request.side_effect = native.Disconnected()
        self.assertEqual(self.run_cli("status", code=6)["next_action"], "reconnect")
        self.run_cli("get", "23", "--game", "9", code=1)
        self.request.assert_called_once()
        self.install.assert_not_called()
        self.clock.sleep.assert_not_called()
