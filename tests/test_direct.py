import os
import socket
import stat
import tempfile
import unittest
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from bggcli import direct

_URL = "https://publisher.example/rules.pdf"
_PDF = b"%PDF-1.3\n%%EOF\n"


class Response(BytesIO):
    def __init__(self, body=_PDF, *, status=200, length=None, headers=None):
        super().__init__(body)
        self.code = status
        self.length = length
        self.headers = Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "download"
        patcher = patch.object(direct, "_opener")
        self.addCleanup(patcher.stop)
        self.open = patcher.start().return_value.open

    def test_download_sends_no_credentials_and_keeps_source_without_query(self):
        headers = {"Content-Type": "application/pdf", "Set-Cookie": "server_cookie=ignored"}
        self.open.side_effect = [
            Response(
                status=302,
                headers={
                    "Location": "https://cdn.publisher.example/rules.pdf?sig=redirect",
                    "Set-Cookie": "server_cookie=ignored",
                },
            ),
            Response(headers=headers, length=len(_PDF)),
        ]
        with patch.dict(os.environ, {"BGG_TOKEN": "secret"}):
            result = direct.download(_URL + "?sig=original#section", self.target)
        self.assertEqual(result, {"name": "rules.pdf", "url": _URL})
        self.assertEqual(self.target.read_bytes(), _PDF)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o600)
        requests = [call.args[0] for call in self.open.call_args_list]
        urls = [urlsplit(request.full_url) for request in requests]
        self.assertEqual([url.netloc for url in urls], ["publisher.example", "cdn.publisher.example"])
        self.assertEqual([url.query for url in urls], ["sig=original", "sig=redirect"])
        for request in requests:
            self.assertEqual(request.header_items(), [])

    def test_content_disposition_supplies_filename(self):
        disposition = {"Content-Disposition": "attachment; filename*=UTF-8''%E8%A7%84%E5%88%99.pdf"}
        self.open.return_value = Response(headers=disposition)
        self.assertEqual(
            direct.download("https://publisher.example/?sig=hidden", self.target),
            {
                "name": "规则.pdf",
                "url": "https://publisher.example/",
            },
        )

    def test_rejects_non_https_nonstandard_ports_local_addresses_and_bgg(self):
        urls = [
            "http://publisher.example/rules.pdf",
            "https://publisher.example:8443/rules.pdf",
            "https://person:secret@publisher.example/rules.pdf",
            "https://localhost/rules.pdf",
            "https://127.0.0.1/rules.pdf",
            "https://10.0.0.3/rules.pdf",
            "https://169.254.169.254/rules.pdf",
            "https://[::1]/rules.pdf",
            "https://198.18.1.5/rules.pdf",
            "https://boardgamegeek.com/filepage/123",
            "https://api.geekdo.com/api/files/123",
        ]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValueError) as error:
                direct.download(url, self.target)
            self.assertNotIn("secret", str(error.exception))
        self.open.assert_not_called()

    def test_redirect_is_revalidated_and_errors_do_not_reveal_signed_query(self):
        self.open.return_value = Response(
            status=302,
            headers={"Location": "https://[::1]/rules.pdf?sig=secret"},
        )
        with self.assertRaises(ValueError) as error:
            direct.download(_URL + "?sig=secret", self.target)
        self.assertNotIn("secret", str(error.exception))
        self.open.assert_called_once()
        self.assertFalse(self.target.exists())

    def test_redirect_count_is_bounded(self):
        self.open.side_effect = [
            Response(status=302, headers={"Location": "/rules.pdf"})
            for _ in range(direct._MAX_REDIRECTS + 1)
        ]
        with self.assertRaisesRegex(ValueError, "跳转异常"):
            direct.download(_URL, self.target)
        self.assertEqual(self.open.call_count, direct._MAX_REDIRECTS + 1)

    def test_html_and_challenge_pages_do_not_write_a_file(self):
        cases = [
            Response(headers={"Content-Type": "text/html; charset=utf-8"}),
            Response(headers={"CF-Mitigated": "challenge"}),
            Response(
                "  <!DOCTYPE html><html>验证</html>".encode("utf-16"),
                headers={"Content-Type": "application/pdf"},
            ),
        ]
        for response in cases:
            with self.subTest(headers=response.headers):
                self.open.return_value = response
                with self.assertRaisesRegex(ValueError, "网页或验证页面"):
                    direct.download(_URL, self.target)
                self.assertFalse(self.target.exists())

    def test_size_limit_applies_to_declared_and_streamed_lengths(self):
        limit = 4098
        for response in (Response(length=limit + 1), Response(b"x" * (limit + 1))):
            with self.subTest(length=response.length), patch.object(direct, "MAX_SIZE", limit):
                self.open.return_value = response
                with self.assertRaisesRegex(ValueError, "超过 128 MiB"):
                    direct.download(_URL, self.target)
                self.assertTrue(not self.target.exists() or self.target.stat().st_size <= limit)

    def test_short_body_fails(self):
        self.open.return_value = Response(length=len(_PDF) + 1)
        with self.assertRaisesRegex(ValueError, "下载不完整"):
            direct.download(_URL, self.target)


class AddressTests(unittest.TestCase):
    def test_proxy_configuration_ignores_credentials_and_untrusted_proxy_hosts(self):
        for value in ("http://user:secret@127.0.0.1:7890", "http://remote.example:7890"):
            with (
                self.subTest(value=value),
                patch.object(direct, "getproxies", return_value={"https": value}),
            ):
                with patch.object(direct, "ProxyHandler") as proxy, patch.object(direct, "build_opener"):
                    direct._opener()
                proxy.assert_called_once_with({})

    def test_rejects_any_private_address_before_connecting(self):
        answer = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:192.168.1.5", 443, 0, 0)),
        ]
        with (
            patch.object(socket, "getaddrinfo", return_value=answer),
            patch.object(socket, "socket") as sock,
        ):
            with self.assertRaisesRegex(ValueError, "非公网网络"):
                direct._PublicHTTPS("publisher.example").connect()
        sock.assert_not_called()

    def test_dns_address_is_pinned_and_tls_checks_original_domain(self):
        address = ("93.184.215.14", 443)
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", address)]
        with patch.object(socket, "getaddrinfo", return_value=answer) as resolve:
            with (
                patch.object(socket, "socket") as sock,
                patch.object(direct.ssl, "create_default_context") as tls,
            ):
                direct._PublicHTTPS("publisher.example").connect()
        resolve.assert_called_once_with("publisher.example", 443, type=socket.SOCK_STREAM)
        sock.return_value.connect.assert_called_once_with(address)
        tls.return_value.wrap_socket.assert_called_once_with(
            sock.return_value, server_hostname="publisher.example"
        )

    def test_fake_ip_requires_configured_system_resolver(self):
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.1.5", 443))]
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "resolv.conf"
            with (
                patch.object(direct, "_RESOLVER_CONFIG", config),
                patch.object(socket, "getaddrinfo", return_value=answer),
            ):
                with (
                    patch.object(socket, "socket") as sock,
                    patch.object(direct.ssl, "create_default_context"),
                ):
                    config.write_text("nameserver 192.168.1.1\n", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "非公网网络"):
                        direct._PublicHTTPS("publisher.example").connect()
                    sock.assert_not_called()
                    config.write_text("nameserver 198.18.0.2\n", encoding="utf-8")
                    direct._PublicHTTPS("publisher.example").connect()
                    sock.return_value.connect.assert_called_once_with(("198.18.1.5", 443))


if __name__ == "__main__":
    unittest.main()
