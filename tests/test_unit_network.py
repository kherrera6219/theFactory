"""Offline tests for the unit-test network boundary."""

import socket

import pytest


def test_external_name_blocked_before_dns():
    with pytest.raises(PermissionError, match="External network disabled"):
        socket.getaddrinfo("provider.invalid", 443)


@pytest.mark.parametrize("method", ["connect", "connect_ex"])
def test_external_address_blocked_before_connection(method):
    with socket.socket() as client, pytest.raises(PermissionError, match="External network disabled"):
        getattr(client, method)(("192.0.2.1", 443))


def test_loopback_resolution_still_works():
    assert socket.getaddrinfo("127.0.0.1", 0, flags=socket.AI_NUMERICHOST)
