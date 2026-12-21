import os
import tempfile
import unittest
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPSHandler
from urllib.response import addinfourl

from bggcli import api


class Response(BytesIO):
    def __init__(self, body=b"<items/>", status=200):
        super().__init__(body)
        self.status = status
        self.headers = Message()


def http_error(status, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError("https://boardgamegeek.com/xmlapi2/search", status, "test-only", headers, BytesIO())


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.enter(patch.dict(os.environ, {"BGG_TOKEN": "test-token", "NO_PROXY": "*"}, clear=True))
        self.pace = self.enter(patch.object(api, "_pace"))

    def enter(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_search_uses_authorized_api_and_normalizes_results(self):
        xml = b"""
        <items total="2">
          <item id="13" type="boardgame">
            <name type="primary" value="CATAN"/><yearpublished value="1995"/>
          </item>
          <item id="325" type="boardgameexpansion"><name value="Seafarers"/></item>
        </items>
        """
        with patch.object(api._OPENER, "open", return_value=Response(xml)) as open_request:
            results = api.search("  卡坦 & 航海家  ", exact=True)
        request = open_request.call_args.args[0]
        url = urlsplit(request.full_url)
        self.assertEqual(
            (url.scheme, url.netloc, url.path), ("https", "boardgamegeek.com", "/xmlapi2/search")
        )
        self.assertEqual(
            parse_qs(url.query),
            {
                "query": ["卡坦 & 航海家"],
                "type": ["boardgame,boardgameexpansion"],
                "exact": ["1"],
            },
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        self.assertGreater(open_request.call_args.kwargs["timeout"], 0)
        self.assertEqual(
            results,
            [
                {
                    "id": 13,
                    "name": "CATAN",
                    "year": 1995,
                    "type": "boardgame",
                    "url": "https://boardgamegeek.com/boardgame/13",
                },
                {
                    "id": 325,
                    "name": "Seafarers",
                    "year": None,
                    "type": "boardgameexpansion",
                    "url": "https://boardgamegeek.com/boardgameexpansion/325",
                },
            ],
        )

    def test_game_detail_parses_primary_name_people_and_translated_version(self):
        xml = b"""
        <items>
          <item id="13" type="boardgame">
            <name type="alternate" value="The Settlers of Catan"/>
            <name type="primary" value="CATAN"/>
            <yearpublished value="1995"/>
            <minplayers value="3"/><maxplayers value="4"/>
            <minplaytime value="60"/><maxplaytime value="120"/><playingtime value="120"/>
            <image>//example.test/catan.jpg</image>
            <link type="boardgamemechanic" value="Trading"/>
            <link type="boardgamemechanic" value="Trading"/>
            <link type="boardgamecategory" value="Negotiation"/>
            <link type="boardgamedesigner" value="Klaus Teuber"/>
            <link type="boardgamepublisher" value="KOSMOS"/>
            <versions>
              <item id="12961" type="boardgameversion">
                <name type="primary" value="German first edition"/>
                <yearpublished value="1995"/>
                <link type="boardgamelanguage" value="German"/>
                <link type="boardgamepublisher" value="KOSMOS"/>
              </item>
            </versions>
          </item>
        </items>
        """
        with patch.object(api._OPENER, "open", return_value=Response(xml)) as open_request:
            result = api.game(13)
        url = urlsplit(open_request.call_args.args[0].full_url)
        self.assertEqual(url.path, "/xmlapi2/thing")
        self.assertEqual(parse_qs(url.query)["versions"], ["1"])
        self.assertEqual(parse_qs(url.query)["id"], ["13"])
        self.assertEqual(result["name"], "CATAN")
        self.assertEqual(result["players"], {"min": 3, "max": 4})
        self.assertEqual(result["playtime"], {"min": 60, "max": 120, "typical": 120})
        self.assertEqual(result["mechanics"], ["Trading"])
        self.assertEqual(result["categories"], ["Negotiation"])
        self.assertEqual(result["designers"], ["Klaus Teuber"])
        self.assertEqual(result["publishers"], ["KOSMOS"])
        self.assertEqual(result["image"], "https://example.test/catan.jpg")
        self.assertEqual(
            result["versions"],
            [
                {
                    "id": 12961,
                    "name": "German first edition",
                    "year": 1995,
                    "languages": ["German"],
                    "publishers": ["KOSMOS"],
                }
            ],
        )

    def test_empty_results_and_missing_game(self):
        with patch.object(api._OPENER, "open", side_effect=[Response(), Response()]) as open_request:
            self.assertEqual(api.search("unknown"), [])
            with self.assertRaisesRegex(ValueError, "未找到编号 123"):
                api.game(123)
        search_request = open_request.call_args_list[0].args[0]
        self.assertNotIn("exact", parse_qs(urlsplit(search_request.full_url).query))

    def test_invalid_input_and_missing_token_fail_before_network(self):
        self.assertTrue(api.token_configured())
        with patch.dict(os.environ, {"BGG_TOKEN": " "}):
            self.assertFalse(api.token_configured())
            with self.assertRaisesRegex(ValueError, "BGG_TOKEN"):
                api.search("Catan")
        with patch.dict(os.environ, {"BGG_TOKEN": "test\r\nsecret"}):
            with self.assertRaisesRegex(ValueError, "格式有误"):
                api.search("Catan")
        with self.assertRaisesRegex(ValueError, "关键词"):
            api.search(" ")
        with self.assertRaisesRegex(ValueError, "正整数"):
            api.game(True)
        self.pace.assert_not_called()

    def test_redirect_is_never_followed(self):
        requests = []

        def fake_https_open(request):
            requests.append(request.full_url)
            headers = Message()
            headers["Location"] = "https://example.test/leak"
            response = addinfourl(BytesIO(), headers, request.full_url, 302)
            response.msg = "Found"
            return response

        with patch.object(HTTPSHandler, "https_open", side_effect=fake_https_open):
            with self.assertRaisesRegex(ValueError, "要求跳转"):
                api.game(13)
        self.assertEqual(len(requests), 1)
        self.assertEqual(urlsplit(requests[0]).netloc, "boardgamegeek.com")

    def test_busy_responses_retry_with_pacing_and_server_delay(self):
        responses = [Response(status=202), http_error(503, "11"), Response()]
        with (
            patch.object(api._OPENER, "open", side_effect=responses),
            patch.object(api.time, "sleep") as sleep,
        ):
            self.assertEqual(api.search("Catan"), [])
        self.assertEqual(self.pace.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [5, 11])

    def test_long_rate_limit_and_invalid_token_do_not_retry(self):
        for status, delay, expected in [
            (429, "120", "请求频率"),
            (401, None, "BGG_TOKEN"),
            (403, None, "BGG_TOKEN"),
        ]:
            with self.subTest(status=status):
                error = http_error(status, delay)
                with patch.object(api._OPENER, "open", side_effect=error) as open_request:
                    with self.assertRaisesRegex(ValueError, expected) as error_info:
                        api.search("Catan")
                open_request.assert_called_once()
                self.assertNotIn("test-token", str(error_info.exception))

    def test_connection_timeout_stops_after_three_attempts(self):
        error = URLError(TimeoutError("test-token"))
        with (
            patch.object(api._OPENER, "open", side_effect=error) as open_request,
            patch.object(api.time, "sleep"),
        ):
            with self.assertRaisesRegex(ValueError, "超时") as error_info:
                api.search("Catan")
        self.assertEqual(open_request.call_count, 3)
        self.assertNotIn("test-token", str(error_info.exception))

    def test_malformed_xml_does_not_echo_server_data(self):
        with patch.object(api._OPENER, "open", return_value=Response(b"<broken>test-token")):
            with self.assertRaisesRegex(ValueError, "XML 无法读取") as error_info:
                api.search("Catan")
        self.assertNotIn("test-token", str(error_info.exception))


class PacingTests(unittest.TestCase):
    def test_new_calls_share_timestamp_under_bgg_home(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "bgg"
            with patch.dict(os.environ, {"BGG_HOME": str(home), "BGG_TOKEN": "test-token"}):
                with (
                    patch.object(api.time, "time", side_effect=[100, 100, 102, 105]),
                    patch.object(api.time, "sleep") as sleep,
                ):
                    api._pace()
                    api._pace()
            sleep.assert_called_once_with(3)
            self.assertEqual(
                (home / "api-last-request").read_text(encoding="ascii").strip(), "105.000000"
            )


if __name__ == "__main__":
    unittest.main()
