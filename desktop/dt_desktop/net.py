"""Resolve IPv4 first: some home/campus DNS servers take ~12 s to answer the IPv6 (AAAA) query for hosts
without IPv6 (modal.run, github.com), and Python asks for both on every new connection."""
import socket

_getaddrinfo = socket.getaddrinfo


def _ipv4_first(host, port, family=0, *args, **kwargs):
    if family == 0:
        try:
            return _getaddrinfo(host, port, socket.AF_INET, *args, **kwargs)
        except socket.gaierror:
            pass  # IPv6-only host
    return _getaddrinfo(host, port, family, *args, **kwargs)


def prefer_ipv4() -> None:
    socket.getaddrinfo = _ipv4_first  # process-wide: the app only talks to its own server
