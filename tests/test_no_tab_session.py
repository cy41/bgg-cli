"""真实双附件验收不能误用旧扩展、未登录会话或两次不同的连接。"""

from unittest import TestCase
from unittest.mock import patch

from scripts import verify_session


class BackgroundSessionTests(TestCase):
    def test_other_modes_do_not_start_transfer(self):
        for mode, session in [
            ("dedicated", "signed_in"),
            ("single", "signed_in"),
            (None, "signed_in"),
            (None, "disconnected"),
            (None, "unavailable"),
            ("background", "guest"),
            ("background", "verification_required"),
        ]:
            with (
                self.subTest(mode=mode, session=session),
                patch.object(verify_session, "bridge", return_value=1),
                patch.object(
                    verify_session.web, "browser", return_value=dict(mode=mode, session=session)
                ),
                patch.object(verify_session.verify_rules, "run") as run,
            ):
                with self.assertRaises(ValueError):
                    verify_session.verify()
                run.assert_not_called()

    def test_rejects_first_background_version_without_authorized_links(self):
        state = dict(mode="background", session="signed_in", extension_version="1.3.0")
        with (
            patch.object(verify_session, "bridge", return_value=1),
            patch.object(verify_session.web, "browser", return_value=state),
            patch.object(verify_session.verify_rules, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "重新加载"):
                verify_session.verify()
            run.assert_not_called()

    def test_new_bridge_after_login_is_not_proof(self):
        state = dict(mode="background", session="signed_in", extension_version="1.4.0")
        with (
            patch.object(verify_session, "bridge", side_effect=[1, 2]),
            patch.object(verify_session.web, "browser", return_value=state),
            patch.object(verify_session.verify_rules, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "重连"):
                verify_session.verify()
            run.assert_not_called()

    def test_no_cached_substitution_for_network_or_source_mismatch(self):
        for cached, file_id, expected in [(True, 155409, "实际下载"), (False, 99, "来源不符")]:
            entry = dict(
                via="cache" if cached else "chrome-extension",
                cached=cached,
                game_id=182874,
                sources=[
                    dict(
                        type="bgg",
                        index=1,
                        file_id=file_id,
                        url=f"https://boardgamegeek.com/filepage/{file_id}",
                    )
                ],
            )
            with self.subTest(file_id=file_id), self.assertRaisesRegex(ValueError, expected):
                verify_session.check(entry, *verify_session.FILES[0], False)

    def test_no_mode_changes_or_retry_after_failed_download(self):
        state = dict(mode="background", session="signed_in", extension_version="1.4.0")
        with (
            patch.object(verify_session, "bridge", return_value=1),
            patch.object(verify_session.web, "browser", return_value=state),
            patch.object(verify_session.verify_rules, "run", side_effect=ValueError("登录失效")) as run,
        ):
            with self.assertRaisesRegex(ValueError, "155409 .*登录失效"):
                verify_session.verify()
            run.assert_called_once_with("get", "155409", "--game", "182874", "--refresh")
