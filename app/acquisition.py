import http.client
import re
import socket
import ssl
import time
from ipaddress import ip_address
from typing import Protocol
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.identity import DB, Actor, auth_rate, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/sources", tags=["Data Sources"])
agent = "BusinessIntelligenceDiscovery"
max_body = 512 * 1024


class DiscoveryInput(BaseModel):
    url: str = Field(max_length=2048)


class DiscoveryResult(BaseModel):
    url: str
    signals: list[str]
    recommendations: list[str]


class Connector(Protocol):
    def fetch_snapshot(self, cursor: str | None) -> tuple[list[dict], str | None]:
        """Return authorized source rows and the next synchronization cursor."""


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def destination(url, allowed):
    if any(ord(char) <= 32 or ord(char) == 127 for char in url) or chr(92) in url:
        raise ValueError("Invalid website URL")
    parts = urlsplit(url)
    host = parts.hostname
    if (parts.scheme != "https" or not host or host not in allowed or parts.port not in {None, 443}
            or parts.username is not None or parts.password is not None or parts.fragment):
        raise ValueError("Website must use an approved HTTPS host")
    addresses = {
        record[4][0] for record in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    }
    if not addresses:
        raise ValueError("Website has no address")
    for address in addresses:
        addr = ip_address(address)
        if not addr.is_global or addr.is_multicast or getattr(addr, "ipv4_mapped", None):
            raise ValueError("Website resolves to an unsupported address")
    return host, sorted(addresses)[0], (parts.path or "/") + (("?" + parts.query) if parts.query else "")


def fetch(url, allowed, deadline, robots=None):
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        if robots is not None and not robots.can_fetch(agent, url):
            raise ValueError("Robots policy limits discovery")
        host, address, path = destination(url, allowed)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        conn = PinnedHTTPS(host, address, min(remaining, 4))
        try:
            conn.request("GET", path, headers={"User-Agent": agent, "Accept-Encoding": "identity"})
            reply = conn.getresponse()
            if reply.status in {301, 302, 303, 307, 308}:
                redirection = reply.getheader("Location")
                if not redirection or attempt == 2:
                    raise ValueError("Invalid website redirect")
                previous = urlsplit(url)
                url = urljoin(url, redirection)
                if urlsplit(url).hostname != previous.hostname:
                    raise ValueError("Cross-host redirect requires separate discovery")
                if previous.path == "/robots.txt":
                    raise ValueError("Robots policy redirects are unsupported")
                continue
            if reply.status == 404:
                return url, 404, b""
            if reply.status != 200 or reply.getheader("Content-Encoding", "identity") != "identity":
                raise ValueError("Website response is unavailable")
            chunks = bytearray()
            while True:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                block = reply.read1(8192)
                if not block:
                    return url, 200, bytes(chunks)
                chunks.extend(block)
                if len(chunks) > max_body:
                    raise ValueError("Website response too large")
        finally:
            conn.close()
    raise ValueError("Too many redirects")


def inspect_website(url, allowed):
    deadline = time.monotonic() + 10
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    _, _, policy = fetch(robots_url, allowed, deadline)
    robots = RobotFileParser()
    robots.parse(policy.decode("utf-8", errors="replace").splitlines())
    if not robots.can_fetch(agent, url):
        raise ValueError("Robots policy limits discovery")
    final_url, status, raw = fetch(url, allowed, deadline, robots)
    if status != 200 or not robots.can_fetch(agent, final_url):
        raise ValueError("Page unavailable for discovery")
    html = raw.decode("utf-8", errors="replace").lower()
    signals = []
    recommendations = []
    for marker, label, recommendation in [
        ("cdn.shopify.com", "shopify", "Review authorization for the Shopify Admin API."),
        ("woocommerce", "woocommerce", "Review authorized WooCommerce REST API access."),
        ("wp-content", "wordpress", "Review documented WordPress REST API endpoints."),
        ("application/ld+json", "structured_data", "Review permitted public structured metadata."),
    ]:
        if marker in html:
            signals.append(label)
            recommendations.append(recommendation)
    if re.search(r"^sitemap:", policy.decode("utf-8", errors="replace"), re.MULTILINE | re.IGNORECASE):
        signals.append("sitemap")
        recommendations.append("Review the documented public sitemap.")
    return DiscoveryResult(url=final_url, signals=signals, recommendations=recommendations)


@router.post("/website-discovery")
def website_discovery(workspace_id: UUID, payload: DiscoveryInput, request: Request,
                      conn: DB, user: Actor) -> DiscoveryResult:
    membership(conn, workspace_id, user, {"owner", "administrator", "analyst"})
    allowed = request.app.state.settings.website_discovery_hosts
    if not allowed:
        raise HTTPException(503, "Website discovery is disabled")
    auth_rate(request, f"website-discovery:{workspace_id}")
    try:
        return inspect_website(payload.url, allowed)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise HTTPException(502, "Website discovery could not reach the source") from exc
