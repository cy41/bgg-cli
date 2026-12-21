"""从用户指定的公开 HTTPS 直链下载附件。"""

import ipaddress
import os
import re
import socket
import ssl
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
    getproxies,
)

from .i18n import tr
from .library import MAX_SIZE

_TIMEOUT = 15
_MAX_REDIRECTS = 4
_REDIRECTS = {301, 302, 303, 307, 308}
_FAKE_IP_RANGE = ipaddress.ip_network("198.18.0.0/15")
_RESOLVER_CONFIG = Path("/etc/resolv.conf")
_BGG_DOMAINS = (
    "boardgamegeek.com",
    "rpggeek.com",
    "videogamegeek.com",
    "geekdo.com",
    "geekdo-files.com",
    "geekdo-images.com",
    "geekdo-static.com",
)
_HTML = re.compile(
    rb"^<(?:!doctype\s+html\b|!--|(?:html|head|body|script|title|meta|iframe|div|form|h[1-6])\b)", re.I
)
_LINK_ERROR = (
    "Enter a public HTTPS link directly to the publisher’s file.",
    "请输入出版社的公开 HTTPS 下载直链。",
)
_SIZE_ERROR = ("The download exceeds 128 MiB.", "下载文件超过 128 MiB。")
_WEBPAGE_ERROR = (
    "The server returned a web page or a verification prompt. Use a direct link to the publisher’s file.",
    "服务器返回了网页或验证页面。请使用出版社的文件下载直链。",
)


def _public_address(value):
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address):
        if address.scope_id or address.is_site_local or address.sixtofour or address.teredo:
            return False
        address = address.ipv4_mapped or address
    return address.is_global and not address.is_multicast and not address.is_reserved


def _proxy_ip(value):
    return ipaddress.ip_address(value) in _FAKE_IP_RANGE


def _resolver_uses_fake_ips():
    """仅当系统 DNS 配置指向 198.18.0.0/15 时放行该段的域名解析结果。"""
    try:
        config = _RESOLVER_CONFIG.read_text(encoding="utf-8")
        servers = re.findall(r"^\s*nameserver\s+(\S+)", config, re.M)
        return bool(servers) and all(_proxy_ip(server) for server in servers)
    except (ValueError, OSError):
        return False


def _parse(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii")
        port = parts.port
    except ValueError:
        raise ValueError(tr(*_LINK_ERROR)) from None
    if parts.scheme != "https" or not host or parts.username is not None or port not in (None, 443):
        raise ValueError(tr(*_LINK_ERROR))
    if any(host == domain or host.endswith("." + domain) for domain in _BGG_DOMAINS):
        raise ValueError(
            tr(
                "For BGG attachments, use bgg get with the file page ID or URL.",
                "BGG 文件请使用文件页下载流程。",
            )
        )
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _public_address(host):
            raise ValueError(tr(*_LINK_ERROR))
    elif not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]+", host) or host.endswith(
        (".local", ".localhost", ".home.arpa")
    ):
        raise ValueError(tr(*_LINK_ERROR))
    return parts, host


def _public_addresses(host, port):
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    non_public = [addr[0] for _, _, _, _, addr in addresses if not _public_address(addr[0])]
    if not addresses or (
        non_public and not (all(_proxy_ip(value) for value in non_public) and _resolver_uses_fake_ips())
    ):
        raise ValueError(
            tr("The download URL resolves to a non-public address. ", "下载地址指向非公网网络。")
            + tr(*_LINK_ERROR)
        )
    return addresses


class _PublicHTTPS(HTTPConnection):
    default_port = 443

    def connect(self):
        addresses = _public_addresses(self.host, self.port)
        context = ssl.create_default_context()
        # 直接使用已校验的 IP，TLS 仍用域名校验证书。
        for family, kind, protocol, _, address in addresses:
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(self.timeout)
                sock.connect(address)
                self.sock = context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError:
                sock.close()
        raise OSError(tr("Could not connect over HTTPS", "无法建立 HTTPS 连接"))


class _HTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        if request._tunnel_host:
            # 本机已配置的代理负责隧道，仍按系统 DNS 检查其目标。
            _, host = _parse(request.full_url)
            _public_addresses(host, 443)
            return super().https_open(request)
        return self.do_open(_PublicHTTPS, request)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener():
    raw = getproxies().get("https", "")
    try:
        proxy = urlsplit(raw)
        allowed = (
            proxy.scheme == "http"
            and proxy.port
            and proxy.username is None
            and (proxy.hostname in {"127.0.0.1", "::1", "localhost"})
        )
    except ValueError:
        allowed = False
    proxies = {"https": raw} if allowed else {}
    return build_opener(ProxyHandler(proxies), _HTTPSHandler(), _NoRedirect())


def _request_url(parts, host):
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=")
    query = quote(parts.query, safe="/%?:@!$&'()*+,;=")
    netloc = f"[{host}]" if ":" in host else host
    return parts._replace(netloc=netloc, path=path, query=query, fragment="").geturl()


def _write_file(response, target):
    media_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
    challenge = response.getheader("CF-Mitigated", "").strip().lower() == "challenge"
    if media_type in {"text/html", "application/xhtml+xml"} or challenge:
        raise ValueError(tr(*_WEBPAGE_ERROR))
    if response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
        raise ValueError(
            tr("The server used an unsupported content encoding. ", "服务器返回了无法校验的内容编码。")
            + tr(*_LINK_ERROR)
        )

    length = response.length
    if length is not None and length > MAX_SIZE:
        raise ValueError(tr(*_SIZE_ERROR))
    block = response.read(min(4096, MAX_SIZE + 1))
    if not block:
        raise ValueError(tr("The downloaded file is empty. ", "下载文件为空。") + tr(*_LINK_ERROR))
    head = block.replace(b"\x00", b"").lstrip()
    for bom in (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff"):
        head = head.removeprefix(bom)
    if _HTML.match(head.lstrip()):
        raise ValueError(tr(*_WEBPAGE_ERROR))

    written = 0
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
    with os.fdopen(os.open(target, flags, 0o600), "wb") as out:
        while block:
            written += len(block)
            if written > MAX_SIZE:
                raise ValueError(tr(*_SIZE_ERROR))
            out.write(block)
            block = response.read(min(1024 * 1024, MAX_SIZE - written + 1))
    if length is not None and length != written:
        raise ValueError(tr("The download is incomplete. Try again.", "文件下载不完整。请重试。"))


def download(url: str, target: Path) -> dict:
    """下载一个文件，返回可用于归档的文件名和去掉查询参数的原始链接。"""
    url = url.strip()
    original, host = _parse(url)
    source = original._replace(query="", fragment="").geturl()
    parts = original
    original_name = unquote(original.path.rsplit("/", 1)[-1])
    opener = _opener()
    try:
        for hop in range(_MAX_REDIRECTS + 1):
            request = Request(_request_url(parts, host))
            try:
                response = opener.open(request, timeout=_TIMEOUT)
            except HTTPError as error:
                response = error
            with response:
                if response.code in _REDIRECTS:
                    location = response.headers.get("Location")
                    if not location or hop == _MAX_REDIRECTS:
                        raise ValueError(
                            tr("Invalid download redirect. ", "下载链接跳转异常。") + tr(*_LINK_ERROR)
                        )
                    url = urljoin(url, location)
                    parts, host = _parse(url)
                    continue
                if response.code != 200:
                    raise ValueError(
                        tr(
                            f"The server rejected the download (HTTP {response.code}). ",
                            f"服务器拒绝下载（HTTP {response.code}）。",
                        )
                        + tr(*_LINK_ERROR)
                    )
                name = (
                    response.headers.get_filename()
                    or original_name
                    or unquote(parts.path.rsplit("/", 1)[-1])
                )
                name = Path(name.replace("\\", "/")).name
                if not name or name in {".", ".."}:
                    raise ValueError(
                        tr("The download URL did not provide a filename. ", "下载链接未提供文件名。")
                        + tr(*_LINK_ERROR)
                    )
                _write_file(response, target)
                return {"name": name, "url": source}
    except (OSError, HTTPException, UnicodeError):
        raise ValueError(
            tr(
                "Could not complete the download. Check your network and the public direct link.",
                "无法完成下载。请检查网络和公开下载直链。",
            )
        ) from None
