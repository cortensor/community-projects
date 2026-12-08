"""Block external network access while allowing opt-in loopback SDK tests."""

import ipaddress
import socket

import pytest


def _is_loopback(address: object) -> bool:
    if not isinstance(address, tuple) or not address:
        return False
    host = address[0]
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="replace")
    if not isinstance(host, str):
        return False
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def block_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    allow_loopback = request.node.get_closest_marker("allow_loopback") is not None
    create_connection = socket.create_connection
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex

    def check_address(address: object) -> None:
        if allow_loopback and _is_loopback(address):
            return
        raise AssertionError("external network access is forbidden in ClaimLedger tests")

    def guarded_create_connection(address: object, *args: object, **kwargs: object):
        check_address(address)
        return create_connection(address, *args, **kwargs)

    def guarded_connect(sock: socket.socket, address: object) -> object:
        check_address(address)
        return connect(sock, address)

    def guarded_connect_ex(sock: socket.socket, address: object) -> object:
        check_address(address)
        return connect_ex(sock, address)

    request.config.addinivalue_line(
        "markers", "allow_loopback: permit connections to the local test provider only"
    )
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
