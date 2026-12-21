from unittest import TestCase
from unittest.mock import patch

from scripts import verify_rules


class LiveChecks(TestCase):
    def test_cache_can_never_be_a_download(self):
        with patch.object(verify_rules, "run", return_value={"cached": True, "via": "cache"}) as run:
            with self.assertRaisesRegex(ValueError, "没有通过 Chrome 实际下载"):
                verify_rules.verify()
            run.assert_called_once_with(*verify_rules.GET, "--refresh")

    def test_no_retries_on_unavailable(self):
        with patch.object(verify_rules, "run", side_effect=ValueError("未连接")) as run:
            with self.assertRaisesRegex(ValueError, "未连接"):
                verify_rules.verify()
            run.assert_called_once()
