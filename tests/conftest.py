"""No test may use the network: model calls are replaced by fakes (dependency_overrides in
the API tests), Redis by fakeredis, embeddings by stand-ins. Any connection to a host other
than localhost fails the test, so a fake that is missing shows up as an error instead of a
silent API call."""

import socket

import pytest

LOCAL = {"127.0.0.1", "::1", "localhost"}


class NetworkAccess(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def guard(method):
        def connect(self, address):
            if isinstance(address, tuple) and address[0] not in LOCAL:
                raise NetworkAccess(f"a test tried to connect to {address[0]}:{address[1]}")
            return method(self, address)
        return connect

    monkeypatch.setattr(socket.socket, "connect", guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guard(socket.socket.connect_ex))
