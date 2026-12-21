import os
import struct
import tempfile
import unittest
import zlib
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.response import addinfourl

from bggcli import originals

_ID = 2706298
_URL = "https://cf.geekdo-images.com/example__original/img/signed-example=/0x0/filters:format(jpeg)/pic2706298.jpg"


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


_PNG = (
    b"\x89PNG\r\n\x1a\n"
    + _chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 3, 8, 2, 0, 0, 0))
    + _chunk(b"IDAT", zlib.compress((b"\x00" + b"\xff\x00\x00" * 2) * 3))
    + _chunk(b"IEND", b"")
)


class Response(BytesIO):
    def __init__(self, body=_PNG, content_type="image/png", length=None):
        super().__init__(body)
        self.status = 200
        self.length = length
        self.headers = Message()
        self.headers["Content-Type"] = content_type


class OriginalsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_validates_the_exact_original_host_path_and_image(self):
        self.assertTrue(originals.valid(_URL, _ID))
        self.assertTrue(originals.valid(_URL.replace("filters:format(jpeg)/", ""), _ID))
        self.assertTrue(originals.valid(_URL.replace("jpeg", "webp").replace(".jpg", ".webp"), _ID))
        for url in (
            _URL.replace("https://", "http://"),
            _URL.replace("cf.geekdo-images.com", "cf.geekdo-images.com.attacker.example"),
            _URL.replace("cf.geekdo-images.com", "secret@cf.geekdo-images.com"),
            _URL.replace("cf.geekdo-images.com", "cf.geekdo-images.com:443"),
            _URL.replace("__original", "__imagepage"),
            _URL.replace("0x0", "900x600"),
            _URL.replace("0x0", "0x0/filters:resize(900)"),
            _URL.replace("signed-example=", "../signed-example="),
            _URL + "?signature=secret",
            _URL + "#fragment",
        ):
            with self.subTest(url=url):
                self.assertFalse(originals.valid(url, _ID))
        self.assertFalse(originals.valid(_URL, _ID - 1))

    @unittest.skipUnless(Path("/usr/bin/sips").is_file(), "需要 macOS sips")
    def test_returns_identical_bytes_native_dimensions_and_real_suffix(self):
        with patch.dict(os.environ, {"BGG_TOKEN": "secret"}):
            with patch.object(
                originals._OPENER, "open", return_value=Response(length=len(_PNG))
            ) as opened:
                path, width, height = originals.fetch(_URL, _ID, self.folder)
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, _URL)
        self.assertIsNone(request.get_header("Authorization"))
        self.assertIsNone(request.get_header("Cookie"))
        self.assertEqual((path.name, width, height), (f"pic{_ID}.png", 2, 3))
        self.assertEqual(path.read_bytes(), _PNG)
        self.assertEqual(list(self.folder.iterdir()), [path])

    def test_invalid_url_fails_before_a_connection(self):
        with patch.object(originals._OPENER, "open") as opened:
            with self.assertRaisesRegex(ValueError, "编号不匹配"):
                originals.fetch(_URL, _ID - 1, self.folder)
        opened.assert_not_called()

    def test_403_and_429_are_blocked_without_leaking_signature(self):
        for code in (403, 429):
            error = HTTPError(_URL, code, "signed-example", {}, BytesIO())
            with self.subTest(code=code), patch.object(originals._OPENER, "open", side_effect=error):
                with self.assertRaisesRegex(originals.Blocked, str(code)) as raised:
                    originals.fetch(_URL, _ID, self.folder)
                self.assertNotIn("signed-example", str(raised.exception))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_real_opener_never_follows_a_redirect(self):
        headers = Message()
        headers["Location"] = "https://example.invalid/secret"
        response = addinfourl(BytesIO(), headers, _URL, 302)
        response.msg = "Found"
        with patch.object(originals._CDNHTTPS, "https_open", return_value=response) as https:
            with self.assertRaisesRegex(ValueError, "HTTP 302") as raised:
                originals.fetch(_URL, _ID, self.folder)
        https.assert_called_once()
        self.assertNotIn("secret", str(raised.exception))

    def test_discards_html_mismatched_type_and_truncated_images(self):
        html = b"<!doctype html><title>Verify</title>"
        for response in (
            Response(html, "text/html"),
            Response(html),
            Response(_PNG, "image/jpeg"),
            Response(_PNG[:-3]),
        ):
            with self.subTest(type=response.headers.get_content_type()):
                with patch.object(originals._OPENER, "open", return_value=response):
                    with self.assertRaises(ValueError):
                        originals.fetch(_URL, _ID, self.folder)
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_enforces_size_after_headers_as_well_as_during_download(self):
        for response in (Response(length=len(_PNG)), Response()):
            with (
                self.subTest(length=response.length),
                patch.object(originals, "_MAX_SIZE", len(_PNG) - 1),
            ):
                with patch.object(originals._OPENER, "open", return_value=response):
                    with self.assertRaisesRegex(ValueError, "128 MiB"):
                        originals.fetch(_URL, _ID, self.folder)
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_enforces_download_deadline(self):
        with patch.object(originals.time, "monotonic", side_effect=[0, originals._DOWNLOAD_TIMEOUT + 1]):
            with patch.object(originals._OPENER, "open", return_value=Response()):
                with self.assertRaisesRegex(ValueError, "下载超时"):
                    originals.fetch(_URL, _ID, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
