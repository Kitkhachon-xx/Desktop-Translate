import socket

import pytest

from dt_desktop import net


def test_unspecified_family_asks_ipv4_first(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "_getaddrinfo", lambda host, port, family=0, *a, **k: calls.append(family) or ["v4"])
    assert net._ipv4_first("example.com", 443) == ["v4"] and calls == [socket.AF_INET]


def test_falls_back_when_host_has_no_ipv4(monkeypatch):
    calls = []

    def fake(host, port, family=0, *a, **k):
        calls.append(family)
        if family == socket.AF_INET:
            raise socket.gaierror("no A record")
        return ["v6"]

    monkeypatch.setattr(net, "_getaddrinfo", fake)
    assert net._ipv4_first("v6only.example", 443) == ["v6"] and calls == [socket.AF_INET, 0]


def test_explicit_family_is_untouched(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "_getaddrinfo", lambda host, port, family=0, *a, **k: calls.append(family) or ["x"])
    net._ipv4_first("h", 1, socket.AF_INET6)
    assert calls == [socket.AF_INET6]
