import socket

import pytest

from app.acquisition import destination, inspect_website


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.169.254", "10.1.1.1", "::1", "224.1.1.1"])
def test_discovery_blocks_private_and_special_dns(address, monkeypatch):
    def lookup(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443)),
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 443))]

    monkeypatch.setattr("app.acquisition.socket.getaddrinfo", lookup)
    with pytest.raises(ValueError, match="unsupported address"):
        destination("https://example.test/", {"example.test"})


def test_disallows_unapproved_hosts_and_url_credentials():
    for url in ["https://unapproved.test", "https://x@example.test/", "http://example.test",
                "https://example.test:444/"]:
        with pytest.raises(ValueError):
            destination(url, {"example.test"})


def test_public_signal_inspection_from_synthetic_site(monkeypatch):
    def fetch(url, allowed, deadline, robots=None):
        if url.endswith("/robots.txt"):
            return url, 200, b"User-agent: *\nDisallow: /private\nSitemap: https://example.test/map.xml"
        assert robots and robots.can_fetch("BusinessIntelligenceDiscovery", url)
        return url, 200, b'<script src="https://cdn.shopify.com/example.js"></script>'

    monkeypatch.setattr("app.acquisition.fetch", fetch)
    result = inspect_website("https://example.test/", {"example.test"})
    assert result.signals == ["shopify", "sitemap"]
    with pytest.raises(ValueError, match="Robots policy"):
        inspect_website("https://example.test/private", {"example.test"})
