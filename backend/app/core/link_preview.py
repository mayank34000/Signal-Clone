"""Bounded, text-only link previews using async DNS and DNS-pinned sockets."""

from __future__ import annotations

import asyncio
import html
import ipaddress
import re
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import urlsplit

import dns.asyncresolver
import dns.exception
import dns.resolver


MAX_HTML_BYTES = 256 * 1024
MAX_HTTP_HEADER_BYTES = 64 * 1024
FETCH_TIMEOUT_SECONDS = 2.0
URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
IPV6_TRANSLATION_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)


def first_http_url(message: str) -> str | None:
    match = URL_PATTERN.search(message)
    if match is None:
        return None
    return match.group(0).rstrip(".,!?;:)]}")


def _validate_public_addresses(addresses: list[str]) -> list[str]:
    unique_addresses = list(dict.fromkeys(addresses))
    if not unique_addresses:
        raise ValueError("Host has no addresses")
    for address in unique_addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not ip.is_global:
            raise ValueError("Non-public host")
        if isinstance(ip, ipaddress.IPv6Address) and (
            ip.ipv4_mapped is not None
            or ip.sixtofour is not None
            or ip.teredo is not None
            or any(ip in network for network in IPV6_TRANSLATION_NETWORKS)
        ):
            raise ValueError("IPv6 transition addresses are not accepted")
    return unique_addresses


async def _resolve_public_addresses(hostname: str) -> list[str]:
    """Resolve A and AAAA without the blocking system resolver thread pool."""
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return _validate_public_addresses([str(literal)])

    resolver = dns.asyncresolver.Resolver(configure=True)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + FETCH_TIMEOUT_SECONDS

    async def lookup(record_type: str) -> list[str]:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError("DNS resolution timed out")
        try:
            answer = await resolver.resolve(
                hostname,
                record_type,
                lifetime=remaining,
                search=False,
            )
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return []
        return [record.address for record in answer]

    addresses = [
        address
        for answer in await asyncio.gather(lookup("A"), lookup("AAAA"))
        for address in answer
    ]
    return _validate_public_addresses(addresses)


class _MetadataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self._inside_title = False
        self._title_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value or "" for key, value in attrs}
        if tag.lower() == "title":
            self._inside_title = True
        if tag.lower() != "meta":
            return
        key = (values.get("property") or values.get("name") or "").lower()
        content = html.unescape(values.get("content", "")).strip()
        if key in {"og:title", "twitter:title"} and content and not self.title:
            self.title = content
        elif key in {"og:description", "description", "twitter:description"} and content and not self.description:
            self.description = content

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False
            if not self.title:
                self.title = " ".join(self._title_parts).strip()

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self._title_parts.append(data)


async def _read_line(reader: asyncio.StreamReader) -> bytes:
    line = await reader.readline()
    if not line or len(line) > MAX_HTTP_HEADER_BYTES:
        raise ValueError("Invalid or oversized HTTP header")
    return line


async def _read_chunked_body(reader: asyncio.StreamReader) -> bytes | None:
    chunks: list[bytes] = []
    total = 0
    while True:
        line = await _read_line(reader)
        size_text = line.split(b";", 1)[0].strip()
        if not size_text or re.fullmatch(rb"[0-9A-Fa-f]+", size_text) is None:
            raise ValueError("Invalid chunk size")
        try:
            chunk_size = int(size_text, 16)
        except ValueError as exc:
            raise ValueError("Invalid chunk size") from exc
        if chunk_size == 0:
            # Consume bounded trailer headers before returning.
            trailer_bytes = 0
            while True:
                trailer = await _read_line(reader)
                trailer_bytes += len(trailer)
                if trailer_bytes > MAX_HTTP_HEADER_BYTES:
                    raise ValueError("Oversized HTTP trailers")
                if trailer in (b"\r\n", b"\n"):
                    return b"".join(chunks)
                if trailer[:1] in (b" ", b"\t") or b":" not in trailer:
                    raise ValueError("Malformed HTTP trailer")
        total += chunk_size
        if total > MAX_HTML_BYTES:
            return None
        chunks.append(await reader.readexactly(chunk_size))
        if await reader.readexactly(2) != b"\r\n":
            raise ValueError("Invalid chunk terminator")


async def _read_html(url: str, hostname: str, address: str, secure: bool) -> bytes | None:
    parsed = urlsplit(url)
    port = 443 if secure else 80
    target = parsed.path or "/"
    if parsed.query:
        target += f"?{parsed.query}"

    ip = ipaddress.ip_address(address)
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    sockaddr = (address, port, 0, 0) if ip.version == 6 else (address, port)
    raw_socket = socket.socket(family, socket.SOCK_STREAM)
    raw_socket.setblocking(False)
    writer: asyncio.StreamWriter | None = None
    try:
        loop = asyncio.get_running_loop()
        await loop.sock_connect(raw_socket, sockaddr)
        reader, writer = await asyncio.open_connection(
            sock=raw_socket,
            ssl=ssl.create_default_context() if secure else None,
            server_hostname=hostname if secure else None,
            limit=MAX_HTTP_HEADER_BYTES,
        )
        raw_socket = None
        host_header = f"[{hostname}]" if ":" in hostname else hostname
        request = (
            f"GET {target} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "User-Agent: SignalCloneLinkPreview/1.0\r\n"
            "Accept: text/html\r\n"
            "Accept-Encoding: identity\r\n"
            "Connection: close\r\n\r\n"
        )
        writer.write(request.encode("ascii"))
        await writer.drain()

        status_line = await _read_line(reader)
        try:
            status_fields = status_line.decode("latin-1").rstrip("\r\n").split(None, 2)
            protocol, status_text = status_fields[:2]
            status = int(status_text)
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid HTTP status line") from exc
        if protocol not in {"HTTP/1.0", "HTTP/1.1"} or status != 200:
            # Redirects are deliberately never followed.
            return None

        headers: dict[str, str] = {}
        header_bytes = len(status_line)
        while True:
            line = await _read_line(reader)
            header_bytes += len(line)
            if header_bytes > MAX_HTTP_HEADER_BYTES:
                raise ValueError("Oversized HTTP headers")
            if line in (b"\r\n", b"\n"):
                break
            if line[:1] in (b" ", b"\t") or b":" not in line:
                raise ValueError("Invalid HTTP header")
            name, value = line.decode("latin-1").split(":", 1)
            header_name = name.strip().lower()
            if not header_name or header_name in headers:
                raise ValueError("Duplicate or empty HTTP header")
            headers[header_name] = value.strip()

        content_type = headers.get("content-type", "").lower()
        if not content_type.startswith("text/html"):
            return None
        transfer_encoding = headers.get("transfer-encoding", "").lower()
        content_length = headers.get("content-length")
        if transfer_encoding and content_length:
            return None
        if transfer_encoding:
            if transfer_encoding != "chunked":
                return None
            return await _read_chunked_body(reader)
        if content_length is not None:
            if re.fullmatch(r"[0-9]+", content_length) is None:
                return None
            length = int(content_length)
            if length < 0 or length > MAX_HTML_BYTES:
                return None
            return await reader.readexactly(length)

        body = await reader.read(MAX_HTML_BYTES + 1)
        chunks = [body]
        total = len(body)
        while total <= MAX_HTML_BYTES:
            chunk = await reader.read(min(64 * 1024, MAX_HTML_BYTES + 1 - total))
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            total += len(chunk)
        return None
    finally:
        if raw_socket is not None:
            raw_socket.close()
        if writer is not None:
            writer.close()


async def fetch_link_preview(message: str) -> dict | None:
    """Return bounded text metadata within one deadline, or None on failure."""
    url = first_http_url(message)
    if url is None:
        return None
    try:
        async with asyncio.timeout(FETCH_TIMEOUT_SECONDS):
            parsed = urlsplit(url)
            if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                return None
            if parsed.username is not None or parsed.password is not None:
                return None
            secure = parsed.scheme.lower() == "https"
            if parsed.port not in (None, 443 if secure else 80):
                return None
            hostname = parsed.hostname.encode("idna").decode("ascii").lower()
            addresses = await _resolve_public_addresses(hostname)

            document: bytes | None = None
            for address in addresses:
                try:
                    document = await _read_html(url, hostname, address, secure)
                except (OSError, ssl.SSLError, asyncio.IncompleteReadError):
                    document = None
                    continue
                if document is not None:
                    break
            if not document:
                return None

            parser = _MetadataParser()
            parser.feed(document.decode("utf-8", errors="replace"))
            title = (parser.title or hostname).strip()[:200]
            description = parser.description.strip()[:400] or None
            return {
                "url": url[:2048],
                "domain": hostname[:253],
                "title": title,
                "description": description,
            }
    except (TimeoutError, OSError, ValueError, UnicodeError, dns.exception.DNSException, ssl.SSLError):
        return None
    except Exception:
        # Preview metadata is optional; never fail delivery or persistence.
        return None
